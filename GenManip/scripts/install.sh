#!/bin/bash

export CUDA_HOME=/usr/local/cuda-12.1
export PATH=$CUDA_HOME/bin:$PATH
export LD_LIBRARY_PATH=$CUDA_HOME/lib64:$LD_LIBRARY_PATH

# Isaac Sim 6 should be launched from the local installation, not installed via pip here.
# Source Isaac Sim's environment before running GenManip, for example:
#   source /home/sim/isaacsim/_build/linux-x86_64/release/setup_conda_env.sh
# Then install the remaining Python dependencies in that environment.

sudo apt install git-lfs
mkdir -p saved/envs
cd saved/envs
git clone https://github.com/NVlabs/curobo.git
cd curobo
pip install -e . --no-build-isolation

pip install -r requirements.txt