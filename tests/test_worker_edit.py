"""Non-Qt integration test for saving through the spawned worker."""
import multiprocessing as mp
from pathlib import Path
import sys
import pymupdf as fitz
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from pdf_works.workers.renderer import run_worker


def test_worker_export(tmp_path):
    src=tmp_path/'sample.pdf'
    doc=fitz.open()
    for n in range(3):
        p=doc.new_page(width=250,height=350)
        p.insert_text((35,45),f'P{n}')
    doc.save(src)
    doc.close()
    dest=tmp_path/'saved.pdf'
    context=mp.get_context('spawn')
    requests=context.Queue(maxsize=24)
    results=context.Queue(maxsize=12)
    process=context.Process(target=run_worker,args=(requests,results))
    process.start()
    try:
        requests.put({'id':1,'generation':1,'op':'open','path':str(src)})
        assert results.get(timeout=10)['status']=='ok'
        requests.put({'id':2,'generation':1,'op':'export','path':str(src),
                      'destination':str(dest),'pages':[(2,90),(0,0)]})
        result=results.get(timeout=15)
        assert result['status']=='ok', result
        assert result['count']==2
        with fitz.open(dest) as saved:
            assert saved[0].rotation == 90
            assert saved[0].get_text().strip()=='P2'
            assert saved[1].get_text().strip()=='P0'
        requests.put({'id':3,'generation':1,'op':'export','path':str(src),
                      'destination':str(src),'pages':[(0,0)]})
        assert results.get(timeout=15)['status']=='error'
    finally:
        requests.put({'op':'stop'})
        process.join(timeout=8)
        if process.is_alive(): process.terminate()
        requests.close()
        results.close()
    assert process.exitcode==0


def test_worker_r2_mixed_sources(tmp_path):
    sources = [tmp_path / "a.pdf", tmp_path / "b.pdf"]
    for i, path in enumerate(sources):
        with fitz.open() as doc:
            for j in range(2):
                doc.new_page(width=240+i*20, height=320).insert_text((30,50), f"S{i}P{j}")
            doc.save(path)
    original = [p.read_bytes() for p in sources]
    ctx = mp.get_context("spawn")
    requests, results = ctx.Queue(maxsize=24), ctx.Queue(maxsize=12)
    process = ctx.Process(target=run_worker,args=(requests,results))
    process.start()
    def send(op, **kw):
        requests.put({"id":1,"generation":1,"op":op,**kw})
        result = results.get(timeout=25)
        assert result["status"] == "ok", result
        return result
    try:
        send("open", path=str(sources[0]))
        reply = send("add_sources", paths=[str(sources[1])], remaining=100)
        assert reply["labels"][0] == (1, 0, "b.pdf")
        assert send("thumb", page=2, rotation=90)["image"]["width"] > 0
        send("add_blank", width=240, height=320, remaining=100)
        assert send("thumb", page=4, rotation=0)["image"]["height"] > 0
        specs = [(2,90),(0,0),(2,0),(4,0)]
        dest = tmp_path / "mixed.pdf"
        send("export", path=str(sources[0]), destination=str(dest), pages=specs)
        with fitz.open(dest) as pdf:
            assert [p.get_text().strip() for p in pdf] == ["S1P0","S0P0","S1P0",""]
            assert pdf[0].rotation == 90
        folder = tmp_path / "parts"
        folder.mkdir()
        reply = send("split_groups", destination_dir=str(folder), pages=specs,
                     prefix="mixed", mode="fixed", size=2)
        assert reply["count"] == 2
        assert [p.read_bytes() for p in sources] == original
    finally:
        requests.put({"op":"stop"})
        process.join(timeout=10)
        if process.is_alive():
            process.terminate()
            process.join(timeout=3)
        requests.close()
        results.close()
    assert process.exitcode == 0
