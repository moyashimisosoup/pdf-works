"""Non-blocking Qt bridge to a spawned PDF rendering process."""
from __future__ import annotations
import multiprocessing as mp
import queue
import shutil
import tempfile
import time
from pathlib import Path
from typing import Any
from PySide6.QtCore import QObject,QTimer,Signal
from ..core.file_access import remove_partials
from .renderer import PARTIALS,run_worker

# Requests that change which originals the worker knows, in order.
JOURNALED=("open","add_sources","add_blank")
MAX_CONSECUTIVE_FAILURES=2
STALL_SECONDS=60  # one request; the next notices come after twice the time

class PdfBridge(QObject):
    """States: idle, running, recovering, stopped, closed.

    With recover=True an unexpected exit starts a new process with new queues
    and registers the same originals again; edits live in the window.
    """
    result_ready=Signal(dict)
    worker_failed=Signal(str)
    worker_interrupted=Signal(dict)
    worker_restored=Signal()
    worker_stalled=Signal(dict)

    def __init__(self,parent: QObject|None=None,*,recover: bool=False):
        super().__init__(parent)
        self._ctx=mp.get_context("spawn")
        self._recover=recover
        self._process:mp.Process|None=None
        self._temp_dir:str|None=None
        self._counter=0
        self._failures=0
        self._journal:list[dict]=[]
        self._sent:dict[int,dict]={}
        self._restore_id:int|None=None
        self._watched=0
        self._watched_since=0.0
        self._next_notice=STALL_SECONDS
        self.state="idle"
        self._new_channel()
        self._timer=QTimer(self)
        self._timer.setInterval(30)
        self._timer.timeout.connect(self._poll)
        self._health_ticks=0

    def _new_channel(self):
        # Queues of a dead process may hold its locks and must not be reused.
        self._requests:Any=self._ctx.Queue(maxsize=24)
        self._results:Any=self._ctx.Queue(maxsize=12)
        self._active:Any=self._ctx.Value("q",0,lock=False)

    def start(self):
        if self._process and self._process.is_alive(): return
        self._temp_dir=tempfile.mkdtemp(prefix="pdfworks-worker-")
        self._process=self._ctx.Process(target=run_worker,
            args=(self._requests,self._results,self._active,self._temp_dir),daemon=True)
        try:
            self._process.start()
        except Exception:
            self._process=None
            self.state="stopped"
            raise
        self.state="running"
        self._timer.start()

    def send(self,operation:str,**arguments:Any)->int|None:
        if self.state in ("recovering","stopped","closed"):
            return None
        return self._put(operation,arguments)

    def _put(self,operation,arguments):
        self._counter+=1
        request={"id":self._counter,"op":operation,**arguments}
        try:
            self._requests.put_nowait(request)
        except queue.Full:
            return None
        self._sent[self._counter]=request
        while len(self._sent)>64:
            self._sent.pop(next(iter(self._sent)))
        return self._counter

    def _poll(self):
        results=self._results
        for _ in range(4):
            try: response=results.get_nowait()
            except queue.Empty: break
            self._receive(response)
            if results is not self._results or self.state in ("stopped","closed"):
                return
        self._watch()
        self._health_ticks+=1
        if self._health_ticks%34==0 and self._process is not None and not self._process.is_alive():
            self._on_exit(self._process.exitcode)

    def _watch(self):
        """Tell the window when one request takes unusually long."""
        active=self._active.value
        now=time.monotonic()
        if active!=self._watched:
            self._watched,self._watched_since=active,now
            self._next_notice=STALL_SECONDS
        elif active and now-self._watched_since>=self._next_notice:
            seconds=now-self._watched_since
            self._next_notice=2*seconds
            self.worker_stalled.emit({"id":active,"seconds":int(seconds)})

    def cancel(self,*,stalled:bool=False)->bool:
        """Stop the current request by replacing the process.

        PDF libraries cannot be interrupted halfway. Originals are registered
        again as after a crash, and edits live in the window. With stalled=True
        the current request is reported, so that it is not repeated.
        """
        if self.state=="recovering":
            self._give_up("処理を中止しました")
            return True
        if self.state!="running": return False
        self._poll()  # It may have finished in the meantime.
        if self.state!="running" or not self._sent: return False
        culprit=self._sent.get(self._active.value) if stalled else None
        self._interrupt("処理を中止しました",culprit,cancelled=True)
        return True

    def _receive(self,response):
        request=self._sent.pop(response.get("id"),None)
        if response.get("op")=="restore":
            if response.get("id")!=self._restore_id: return
            self._restore_id=None
            if response.get("status")=="ok":
                self.state="running"
                self.worker_restored.emit()
            else:
                self._give_up(response.get("message","原因不明"))
            return
        self._failures=0
        if request is not None and response.get("status")=="ok" and request["op"] in JOURNALED:
            entry={key:value for key,value in request.items() if key!="id"}
            entry["stamps"]=response.get("stamps")
            if request["op"]=="open": self._journal=[entry]
            else: self._journal.append(entry)
        self.result_ready.emit(response)

    def _on_exit(self,exitcode):
        message=f"PDF描画プロセスが終了しました（終了コード: {exitcode}）"
        culprit=self._sent.get(self._active.value)
        self._failures+=1
        self._interrupt(message,culprit)

    def _interrupt(self,message,culprit,cancelled=False):
        partials=self._discard_process()
        if not self._recover:
            self._timer.stop()
            self.state="stopped"
            self.worker_failed.emit(message)
            return
        self.state="recovering"
        self.worker_interrupted.emit({"message":message,"request":culprit,
                                      "cancelled":cancelled,"partials":partials})
        if self.state!="recovering": return
        if not cancelled and self._failures>=MAX_CONSECUTIVE_FAILURES:
            self._give_up(message)
        else:
            self._restart()

    def _give_up(self,message):
        self._timer.stop()
        self._discard_process()
        self.state="stopped"
        self.worker_failed.emit(message)

    def _restart(self):
        self.state="recovering"
        try:
            self._new_channel()
            self.start()
        except Exception as exc:
            self._give_up(str(exc))
            return
        if self._journal:
            self.state="recovering"
            self._restore_id=self._put("restore",{"journal":list(self._journal)})
        else:
            self.worker_restored.emit()

    def retry(self):
        """Try again after an automatic recovery was given up."""
        if self.state=="stopped":
            self._failures=0
            self._restart()

    def _discard_process(self):
        process,self._process=self._process,None
        if process is not None and process.is_alive():
            process.terminate()
            process.join(timeout=0.75)
        self._sent.clear()
        self._restore_id=None
        for channel in (self._requests,self._results):
            channel.cancel_join_thread()
            channel.close()
        partials=[]
        self._watched=0
        if self._temp_dir is not None:
            partials=remove_partials(Path(self._temp_dir)/PARTIALS)
            # Stages of an interrupted job may contain page contents.
            shutil.rmtree(self._temp_dir,ignore_errors=True)
            self._temp_dir=None
        return partials

    def close(self):
        if self.state=="closed": return
        self._timer.stop()
        if self._process is not None and self._process.is_alive():
            try: self._requests.put_nowait({"op":"stop"})
            except queue.Full: pass
            self._process.join(timeout=0.25)
        self.state="closed"
        self._discard_process()
