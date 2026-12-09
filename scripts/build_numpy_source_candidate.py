"""Build NumPy from the exact public source without external BLAS.

Read-only experimental distribution path; standard MSVC runtime terms still
require review. No changes to third-party binaries or machine settings.
"""
from pathlib import Path
import hashlib
import subprocess
import sys
import urllib.request

URL="https://files.pythonhosted.org/packages/4e/3a/8770c288c47f0b5c2a786d3c20e79f66fd245f2d42cd232d7cd5e00e83e5/numpy-2.5.5.tar.gz"
SHA="5cddc243c75114ba845f01b1f87aca1572dbf7b6c2d88636ed3e1d2bccd7f1bf"
ROOT=Path(__file__).resolve().parents[1]

def main():
    from tempfile import TemporaryDirectory
    if sys.platform!="win32" or sys.version_info[:2]!=(3,12):
        raise RuntimeError("Use Windows Python 3.12 x64")
    with TemporaryDirectory(prefix="pdfworks-numpy-source-") as folder:
        path=Path(folder)/"numpy-2.5.5.tar.gz"
        digest=hashlib.sha256()
        count=0
        with urllib.request.urlopen(URL,timeout=90) as src,path.open("xb") as dst:
            while chunk:=src.read(1024*1024):
                count+=len(chunk)
                if count>100_000_000:
                    raise ValueError("Unexpected source archive size")
                digest.update(chunk)
                dst.write(chunk)
        if digest.hexdigest()!=SHA:
            raise ValueError("NumPy source digest mismatch")
        subprocess.run([sys.executable,"-m","pip","install","--no-deps",
                        "--force-reinstall","--no-cache-dir",
                        "--config-settings=setup-args=--vsenv",
                        "--config-settings=setup-args=-Dblas=none",
                        "--config-settings=setup-args=-Dlapack=none",
                        "--config-settings=setup-args=-Dallow-noblas=true",str(path)],check=True)
    import numpy as np
    if np.__version__!="2.5.5":
        raise RuntimeError("Unexpected NumPy version")
    config=np.show_config(mode="dicts")
    deps=config.get("Build Dependencies",{})
    if any(deps.get(name,{}).get("found") is True for name in ("blas","lapack")):
        raise RuntimeError("External BLAS/LAPACK unexpectedly linked")
    # Smart Align uses small matrices and transforms. Verify fallback linalg.
    assert np.allclose(np.linalg.inv(np.eye(3)),np.eye(3))
    print(config,flush=True)

if __name__=="__main__":
    main()
