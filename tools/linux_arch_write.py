# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
import sys, shutil
from pathlib import Path
sys.path[:0] = ['/home/user/build/repsynth/gen/os', '/home/user/build/repsynth/lanes']
import contract, ports, wmlinux
root = Path('/home/user/build/repsynth/.cache/linux-src')
shutil.rmtree(root / 'arch/bwm', ignore_errors=True)
for p, t in ports.linux_arch(contract.machine_contract('bwm')).items():
    f = root / p; f.parent.mkdir(parents=True, exist_ok=True); f.write_text(t)
(root / 'arch/bwm/configs').mkdir(parents=True, exist_ok=True)
(root / 'arch/bwm/configs/defconfig').write_text(wmlinux.defconfig('bwm'))
