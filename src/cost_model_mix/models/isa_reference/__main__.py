import argparse,json
from pathlib import Path
from .safety import load_json,allowed_path
from .calibration import Calibration
from .model import DifferentialModel

def main():
    p=argparse.ArgumentParser(description='BW1000 hardware differential comparison; operator timing is not an input.')
    p.add_argument('case');p.add_argument('--calibration',default='/home/li/dcu/microbench-v2/results/gfx936');p.add_argument('--hardware',default=str((Path(__file__).resolve().parents[4]/'data/prepared/reference/isa')/'calibration/hardware_profile.json'));p.add_argument('--output',required=True)
    a=p.parse_args();model=DifferentialModel(Calibration(a.calibration,load_json(a.hardware)));r=model.compare(load_json(a.case));out=allowed_path(a.output);out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(r,indent=2)+'\n');print(json.dumps({k:r[k] for k in ('id','result','delta_cost','reason')}))
if __name__=='__main__':main()
