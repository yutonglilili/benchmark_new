FROM nvcr.io/nvidia/isaac-sim:5.0.0

# The host uses this user-configured proxy for outbound package downloads.
# It is only used while building the image and can be overridden at build time.
ARG BUILD_PROXY=http://172.21.93.185:7897
ENV HTTP_PROXY=${BUILD_PROXY} \
    HTTPS_PROXY=${BUILD_PROXY} \
    http_proxy=${BUILD_PROXY} \
    https_proxy=${BUILD_PROXY} \
    NO_PROXY=127.0.0.1,localhost,::1 \
    no_proxy=127.0.0.1,localhost,::1

COPY . /workspace/My_Project

# Some local package setup.py files import NumPy while generating metadata.
# Install this small prerequisite before editable installs.
RUN /isaac-sim/kit/python/bin/python3 -m pip install --no-deps --no-build-isolation 'numpy==1.26.4'

# Isaac Lab is distributed as a Python package separately from the Isaac Sim
# base image. Keep its dependencies pinned to the image's own runtime stack.
RUN /isaac-sim/kit/python/bin/python3 -m pip install --no-deps --no-build-isolation isaaclab==2.2.0

# Use Isaac Sim's Python runtime. Install project packages without resolving
# dependencies that could replace Isaac Sim's bundled Torch/NumPy stack.
RUN /isaac-sim/kit/python/bin/python3 -m pip install --no-deps --no-build-isolation \
      --editable /workspace/My_Project/third_party/sam3 \
      --editable /workspace/My_Project \
      --editable /workspace/My_Project/third_party/contact_graspnet_pytorch

RUN /isaac-sim/kit/python/bin/python3 -m pip install --no-deps --no-build-isolation \
      ftfy iopath regex timm importlib_resources viser warp-lang yourdfpy wheel \
      h5py opencv-python python-dotenv open3d decord==0.6.0 \
      pycocotools gymnasium omegaconf openai msgpack-numpy cloudpickle einops \
      mediapy tyro huggingface-hub httpx httpcore triton imageio-ffmpeg 'cuda-core[cu12]' \
      # cuda-core 1.1.1 imports cuda.bindings.cynvvm.  The 12.8.0
      # bindings wheel shipped without that module, while 12.9.4 contains
      # it and remains compatible with the host's CUDA 12 driver.
      'cuda-python==12.9.4' 'cuda-bindings==12.9.4' cuda-pathfinder \
      'nvidia-cuda-nvrtc-cu12==12.8.61' 'nvidia-cuda-runtime-cu12==12.8.57'

# Isaac Lab and the pinned tyro release need these small runtime dependencies.
RUN /isaac-sim/kit/python/bin/python3 -m pip install --no-deps --no-build-isolation \
      flatdict 'prettytable==3.3.0' wcwidth docstring-parser 'tyro==0.8.14' \
      'typing_extensions==4.12.2' rich shtab hidapi 'antlr4-python3-runtime==4.9.3' tqdm

# Docker-only CuRobo compatibility hook.  It filters obsolete virtual-base
# lock entries at runtime for the ARM planner without changing the checked-in
# robot YAML or any evaluation source file.
COPY docker/sitecustomize.py /isaac-sim/kit/python/lib/python3.11/site-packages/sitecustomize.py

# Do not carry the build proxy into runtime containers.
ENV HTTP_PROXY= HTTPS_PROXY= http_proxy= https_proxy=

# The project scripts call `python`; this wrapper initializes Isaac Sim's
# supported Python environment without replacing Isaac Sim's own launcher.
RUN printf '#!/bin/bash\nexec /isaac-sim/python.sh "$@"\n' > /usr/local/bin/python \
    && chmod 755 /usr/local/bin/python

WORKDIR /workspace/My_Project
