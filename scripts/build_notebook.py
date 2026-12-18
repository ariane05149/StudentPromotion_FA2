"""Rebuild the notebook from its readable source parts (notebooks/src/part*.py) and execute it.
Needs: MySQL running, the supplied dataset imported (student_promotion_lo2_lab), and a valid .env.
   python scripts/build_notebook.py            # build + execute (re-trains and re-exports the model)
   python scripts/build_notebook.py --no-run   # only (re)build the unexecuted notebook
"""
import subprocess, sys
from pathlib import Path
import jupytext

ROOT = Path(__file__).resolve().parents[1]
nb_dir = ROOT / "notebooks"
parts = "".join((nb_dir / "src" / f"part{i}.py").read_text(encoding="utf-8") + "\n" for i in (1, 2, 3))
nb = jupytext.reads(parts, fmt="py:percent")
nb.metadata["kernelspec"] = {"name": "python3", "display_name": "Python 3", "language": "python"}
target = nb_dir / "01_LO2_student_promotion_pipeline.ipynb"
jupytext.write(nb, target)
print("notebook written:", target.name)
if "--no-run" not in sys.argv:
    subprocess.run([sys.executable, "-m", "jupyter", "nbconvert", "--to", "notebook", "--execute", "--inplace",
                    "--ExecutePreprocessor.timeout=1200", str(target)], check=True, cwd=nb_dir)
    print("notebook executed – models/promotion_model.joblib and its metadata were re-exported")
