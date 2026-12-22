"""Run a fixed A7R V lab profile inside the dedicated WSL distro."""
import os,sys
from pathlib import Path
base=Path(__file__).resolve().parent
sys.path.insert(0,str(base.parent/'boot'))
os.environ['R5_QEMU11']='1'
import run
if __name__=='__main__':sys.exit(run.run('property',experiment=sys.argv[1]))
