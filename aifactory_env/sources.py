"""Factory startup. Cell installs its own synthetic workload before the first tick."""
from pathlib import Path
from .plant.config import configuration
CONFIG=Path(__file__).parent/'config'
def presets():
    raise ValueError('provide the world configuration')
def trace(cfg):
    if 'calibration' in cfg:
        raise ValueError('this distribution uses synthetic inputs')
    return (),configuration(cfg.get('options',{})),{}

