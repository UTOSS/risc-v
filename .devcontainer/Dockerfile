FROM ghcr.io/utoss/risc-v-toolchain:latest AS risc-v-toolchain

FROM ghcr.io/utoss/quartus:latest AS quartus

FROM ghcr.io/utoss/oss-cad-suite:latest AS oss-cad-suite

FROM ubuntu:22.04

ARG DEBIAN_FRONTEND=noninteractive
ARG KEYRING_PATH=/usr/share/keyrings
ARG APT_SOURCES_PATH=/etc/apt/sources.list.d

# update and upgrade
RUN apt update && apt upgrade -y

# install essentialls
RUN apt update && \
    apt install -y \
    man make build-essential git zsh vim curl wget procps gnupg gnupg2 ca-certificates zip \
    software-properties-common

# unminimize the system
RUN bash -c "yes | unminimize"

# create dev sudo user
RUN useradd --create-home dev && \
    usermod --append --groups sudo dev && \
    apt update && apt install -y sudo && \
    echo '%sudo ALL=(ALL) NOPASSWD:ALL' >> /etc/sudoers

# install dumb init system
USER root
RUN apt update && apt install -y dumb-init

# setup oh-my-zsh
USER dev
ARG DOCKER_OHMYZSH_SCRIPT_NAME=zsh-in-docker.sh
ARG DOCKER_OHMYZSH_SCRIPT_URL=https://github.com/deluan/zsh-in-docker/releases/download/v1.1.3/${DOCKER_OHMYZSH_SCRIPT_NAME}
ARG DOCKER_OHMYZSH_SCRIPT_HASH="ffa8175332ef01b500ace59d03ce7e2f3a7453651e9a37060974bb6536f0706b  ${DOCKER_OHMYZSH_SCRIPT_NAME}"
RUN cd /tmp && \
    wget ${DOCKER_OHMYZSH_SCRIPT_URL} && \
    echo ${DOCKER_OHMYZSH_SCRIPT_HASH} | sha256sum -c && \
    chmod +x ./${DOCKER_OHMYZSH_SCRIPT_NAME} && \
    ./${DOCKER_OHMYZSH_SCRIPT_NAME} -t robbyrussell -p git -p ssh-agent && \
    rm ./${DOCKER_OHMYZSH_SCRIPT_NAME}

# build and install icarus verilog
USER dev
ARG ICARUS_SRC_TAR=s20251012.tar.gz
ARG ICARUS_SRC_URL=https://github.com/steveicarus/iverilog/archive/refs/tags/${ICARUS_SRC_TAR}
ARG ICARUS_SRC_HASH="97776c5dd1ee09157f7cb9f48978c7687b9157b09fa7029c0f9378aac9a6f58c  ${ICARUS_SRC_TAR}"
RUN sudo apt update && sudo apt install -y autoconf gperf make gcc g++ bison flex && \
    cd /tmp && \
    wget ${ICARUS_SRC_URL} && \
    echo ${ICARUS_SRC_HASH} | sha256sum -c && \
    tar -xzf ${ICARUS_SRC_TAR} && \
    cd iverilog-* && sh autoconf.sh && ./configure && make && make check && sudo make install && \
    cd .. && rm ${ICARUS_SRC_TAR} && rm -rf ./iverilog-*

# copy Verilator installation from OSS CAD Suite
USER dev
COPY --from=oss-cad-suite /opt/oss-cad-suite/bin/ /usr/local/bin/
COPY --from=oss-cad-suite /opt/oss-cad-suite/share/verilator/ /usr/local/share/verilator/

# install verilator runtime deps
USER dev
RUN sudo apt update && sudo apt install -y ccache

# copy quartus prime lite installation
USER dev
COPY --from=quartus /opt/quartus /opt/quartus
ENV PATH="/opt/quartus/quartus/bin:${PATH}"

# copy OSS CAD Suite installation
USER dev
COPY --from=oss-cad-suite /opt/oss-cad-suite /opt/oss-cad-suite
COPY --from=oss-cad-suite /etc/profile.d/oss-cad-suite.sh /etc/profile.d/oss-cad-suite.sh
ENV PATH="/opt/oss-cad-suite/bin:${PATH}"

# install cocotb and pyuvm verification dependencies
USER root
COPY test/PyUVM/requirements.txt /tmp/pyuvm-requirements.txt
RUN apt update && apt install -y python3 python3-pip libpython3-dev && \
    python3 -m pip install --no-cache-dir -r /tmp/pyuvm-requirements.txt

# Select system-Python cocotb without shadowing OSS CAD Suite simulator wrappers.
RUN mkdir -p /opt/pyuvm/bin && \
    ln -s /usr/local/bin/cocotb-config /opt/pyuvm/bin/cocotb-config
ENV PATH="/opt/pyuvm/bin:${PATH}"
RUN test "$(command -v cocotb-config)" = /opt/pyuvm/bin/cocotb-config && \
    test "$(cocotb-config --python-bin)" = "$(python3 -c 'import sys; print(sys.executable)')" && \
    python3 -c "import cocotb, pyuvm; assert cocotb.__version__ == '1.9.2'" && \
    test "$(command -v verilator)" = /opt/oss-cad-suite/bin/verilator && \
    verilator --version

# install svlint
USER dev
ARG SVLINT_VERSION=0.9.3
ARG SVLINT_ZIP_NAME=svlint-v${SVLINT_VERSION}-x86_64-lnx.zip
ARG SVLINT_ZIP_URL=https://github.com/dalance/svlint/releases/download/v${SVLINT_VERSION}/${SVLINT_ZIP_NAME}
ARG SVLINT_ZIP_HASH="df44caa38e0cddd09bafa93365d489e47f4823bdda26aa923028c2f06df90456  ${SVLINT_ZIP_NAME}"
RUN mkdir -p /tmp/svlint && \
    cd /tmp/svlint && \
    wget ${SVLINT_ZIP_URL} && \
    echo ${SVLINT_ZIP_HASH} | sha256sum -c && \
    unzip ${SVLINT_ZIP_NAME} && \
    sudo mv bin/* /usr/local/bin/ && \
    cd .. && rm -r /tmp/svlint

# install svls
USER dev
ARG SVLS_VERSION=0.2.12
ARG SVLS_ZIP_NAME=svls-v${SVLS_VERSION}-x86_64-lnx.zip
ARG SVLS_ZIP_URL=https://github.com/dalance/svls/releases/download/v${SVLS_VERSION}/${SVLS_ZIP_NAME}
ARG SVLS_ZIP_HASH="bebdb42731d3d186c7de4263651f0cf06f346f492b30398a128465f50136f33f  ${SVLS_ZIP_NAME}"
RUN mkdir -p /tmp/svls && \
    cd /tmp/svls && \
    wget ${SVLS_ZIP_URL} && \
    echo ${SVLS_ZIP_HASH} | sha256sum -c && \
    unzip ${SVLS_ZIP_NAME} && \
    sudo mv svls /usr/local/bin/ && \
    cd .. && rm -r /tmp/svls

# install riscv toolchain
USER dev
COPY --from=risc-v-toolchain /opt/riscv /opt/riscv
ENV PATH="/opt/riscv/bin:${PATH}"

# install SAIL simulator
USER dev
ARG SAIL_RISCV_VERSION=0.7
ARG SAIL_RISCV_ZIP_NAME=sail_riscv-Linux-x86_64.tar.gz
ARG SAIL_RISCV_ZIP_URL=https://github.com/riscv/sail-riscv/releases/download/${SAIL_RISCV_VERSION}/${SAIL_RISCV_ZIP_NAME}
ARG SAIL_RISCV_ZIP_HASH="6b8c3abc3126ce14911a3dec46ff540a60841ef090898f72c4c6f9b0b825efab  ${SAIL_RISCV_ZIP_NAME}"
RUN mkdir -p /tmp/sail-riscv && \
    cd /tmp/sail-riscv && \
    wget ${SAIL_RISCV_ZIP_URL} && \
    echo ${SAIL_RISCV_ZIP_HASH} | sha256sum -c && \
    tar -xzf ${SAIL_RISCV_ZIP_NAME} && \
    sudo mv sail_riscv-Linux-x86_64/bin/* /usr/local/bin/ && \
    cd .. && sudo rm -r /tmp/sail-riscv && \
    cd /usr/local/bin && \
    sudo mv riscv_sim_rv32d riscv_sim_RV32 && \
    sudo mv riscv_sim_rv64d riscv_sim_RV64

# install riscof
USER dev
RUN pip3 install riscof

# install riscv-dv
USER dev
RUN pip3 install PyYAML bitstring Sphinx Pallets-Sphinx-Themes sphinxcontrib-log-cabinet \
    sphinx-issues sphinx_rtd_theme rst2pdf flake8 pyvsc tabulate pandas
ARG RISCV_DV_VERSION=b7a0b4b0b51346a3c64f159f81ea262d867c14a9
ARG RISCV_DV_TAR_NAME=${RISCV_DV_VERSION}.tar.gz
ARG RISCV_DV_TAR_URL=https://github.com/chipsalliance/riscv-dv/archive/${RISCV_DV_TAR_NAME}
ARG RISCV_DV_TAR_HASH="e95d179b52f3c8dd1566b5b7bf6a5b42c570bfb17cca7f1f2c73460a0c5d0669  ${RISCV_DV_TAR_NAME}"
RUN mkdir -p /tmp/riscv-dv && \
    cd /tmp/riscv-dv && \
    wget ${RISCV_DV_TAR_URL} && \
    echo ${RISCV_DV_TAR_HASH} | sha256sum -c && \
    tar -xzf ${RISCV_DV_TAR_NAME} && \
    sudo mv riscv-dv-* /opt/riscv-dv && \
    cd .. && rm -rf /tmp/riscv-dv
ENV RISCV_DV_HOME=/opt/riscv-dv

# install Nangate45 open cell library
USER root
ARG NANGATE45_LIB_NAME=NangateOpenCellLibrary_typical.lib
ARG NANGATE45_LIB_URL=https://raw.githubusercontent.com/The-OpenROAD-Project/OpenROAD-flow-scripts/master/flow/platforms/nangate45/lib/${NANGATE45_LIB_NAME}
ARG NANGATE45_LIB_HASH="8d540a4d4cf6d09d27c87ad067857a9c0c2eeb023ab7a56e058cd3113db4e9b1  ${NANGATE45_LIB_NAME}"
RUN mkdir -p /opt/pdks/nangate45 && \
    cd /opt/pdks/nangate45 && \
    wget ${NANGATE45_LIB_URL} && \
    echo "${NANGATE45_LIB_HASH}" | sha256sum -c && \
    chmod 644 ${NANGATE45_LIB_NAME}
ENV NANGATE45_LIB=/opt/pdks/nangate45/NangateOpenCellLibrary_typical.lib

# install Nangate45 LEFs (technology + standard cells) for place & route
ARG NANGATE45_PLATFORM_COMMIT=7a57dddc8427845f75a14bd975328ee8717a1c8b
ARG NANGATE45_LEF_URL=https://raw.githubusercontent.com/The-OpenROAD-Project/OpenROAD-flow-scripts/${NANGATE45_PLATFORM_COMMIT}/flow/platforms/nangate45/lef
ARG NANGATE45_TECH_LEF_HASH="834a79295054cd4209178d1bade67c353863c47bb4b3c22ee38b862b7cec37f2  NangateOpenCellLibrary.tech.lef"
ARG NANGATE45_CELLS_LEF_HASH="a43aea339f12a57a63497783e508ba16f3da2dc056d3247dec7d99707c2dedef  NangateOpenCellLibrary.macro.mod.lef"
RUN cd /opt/pdks/nangate45 && \
    wget ${NANGATE45_LEF_URL}/NangateOpenCellLibrary.tech.lef && \
    wget ${NANGATE45_LEF_URL}/NangateOpenCellLibrary.macro.mod.lef && \
    echo "${NANGATE45_TECH_LEF_HASH}" | sha256sum -c && \
    echo "${NANGATE45_CELLS_LEF_HASH}" | sha256sum -c && \
    chmod 644 *.lef

# install OpenROAD (place & route + GUI; bundles OpenSTA for post-PnR timing)
ARG OPENROAD_RELEASE=2024-12-14
ARG OPENROAD_DEB_NAME=openroad_2.0-17598-ga008522d8_amd64-ubuntu-22.04.deb
ARG OPENROAD_DEB_URL=https://github.com/Precision-Innovations/OpenROAD/releases/download/${OPENROAD_RELEASE}/${OPENROAD_DEB_NAME}
ARG OPENROAD_DEB_HASH="40ed178396b0276a5d5dfbbe695c9de9aac9088157a6655be02b39a0cef07207  ${OPENROAD_DEB_NAME}"
RUN cd /tmp && \
    wget ${OPENROAD_DEB_URL} && \
    echo "${OPENROAD_DEB_HASH}" | sha256sum -c && \
    apt-get update && apt-get install -y ./${OPENROAD_DEB_NAME} && \
    rm ${OPENROAD_DEB_NAME} && rm -rf /var/lib/apt/lists/* && \
    openroad -version

# hardening layout figures: matplotlib + lossless PNG optimizer; matplotlib is pinned because the
# checked-in figures must render byte-for-byte the same (keep envs/hardening/requirements.txt in sync)
ARG MATPLOTLIB_VERSION=3.9.2
RUN apt-get update && apt-get install -y --no-install-recommends optipng && \
    rm -rf /var/lib/apt/lists/* && \
    python3 -m pip install --no-cache-dir matplotlib==${MATPLOTLIB_VERSION}

# WaveDrom renderer for the timing diagrams in docs/diagrams/timing (pinned so the checked-in SVGs
# render byte-for-byte the same)
ARG WAVEDROM_VERSION=2.0.3.post3
RUN python3 -m pip install --no-cache-dir wavedrom==${WAVEDROM_VERSION}

# browser-accessible desktop (noVNC) for the OpenROAD GUI and KLayout; started by
# .devcontainer/scripts/start-desktop.sh, right-click the desktop to open them
RUN apt-get update && apt-get install -y --no-install-recommends \
    xvfb x11vnc openbox novnc websockify xterm x11-utils x11-xserver-utils fonts-dejavu-core && \
    rm -rf /var/lib/apt/lists/*

# install KLayout from upstream Ubuntu 22.04 .deb (Ubuntu's apt klayout 0.26.2 segfaults against Ruby 3.0)
ARG KLAYOUT_VERSION=0.30.14
ARG KLAYOUT_DEB_NAME=klayout_${KLAYOUT_VERSION}-1_amd64.deb
ARG KLAYOUT_DEB_URL=https://www.klayout.org/downloads/Ubuntu-22/${KLAYOUT_DEB_NAME}
ARG KLAYOUT_DEB_HASH="ad7bf9f73ad988e783a3db5be19fb22bdcfb5fb7a4aa236f352fb7960d3ca312  ${KLAYOUT_DEB_NAME}"
RUN cd /tmp && \
    wget ${KLAYOUT_DEB_URL} && \
    echo "${KLAYOUT_DEB_HASH}" | sha256sum -c && \
    apt-get update && apt-get install -y --no-install-recommends ./${KLAYOUT_DEB_NAME} && \
    rm ${KLAYOUT_DEB_NAME} && rm -rf /var/lib/apt/lists/* && \
    klayout -v

# install draw.io desktop (run headless via xvfb) for diagram SVG export
# (hash matches Files-SHA256-Hashes.txt published with the release; the .deb does not declare
# its libgbm1/libasound2 runtime deps, so they are installed explicitly)
USER root
ARG DRAWIO_VERSION=32.6.1
ARG DRAWIO_DEB_NAME=drawio-amd64-${DRAWIO_VERSION}.deb
ARG DRAWIO_DEB_URL=https://github.com/jgraph/drawio-desktop/releases/download/v${DRAWIO_VERSION}/${DRAWIO_DEB_NAME}
ARG DRAWIO_DEB_HASH="515a975fbdb982e0d736b6f99248dbbb856a8b07bb72d6d3648a54b850fa33db  ${DRAWIO_DEB_NAME}"
RUN cd /tmp && \
    wget ${DRAWIO_DEB_URL} && \
    echo "${DRAWIO_DEB_HASH}" | sha256sum -c && \
    apt-get update && apt-get install -y --no-install-recommends \
    ./${DRAWIO_DEB_NAME} \
    libgbm1 \
    libasound2 \
    xvfb \
    xauth && \
    rm ${DRAWIO_DEB_NAME} && \
    rm -rf /var/lib/apt/lists/*

# install OpenRAM and pre-generate the Nangate45/FreePDK45 unified dual-port (1rw1r) SRAM macro
ARG OPENRAM_COMMIT=2f7b3866418ac1ce17ad959207a1489033d8c577
ARG OPENRAM_TAR_NAME=${OPENRAM_COMMIT}.tar.gz
ARG OPENRAM_TAR_URL=https://github.com/VLSIDA/OpenRAM/archive/${OPENRAM_TAR_NAME}
ARG OPENRAM_TAR_HASH="c0c8529f8cad9c920a2f1c8d7194eed8560e0072d9d75b50ffc574080658520f  ${OPENRAM_TAR_NAME}"
RUN cd /tmp && \
    wget ${OPENRAM_TAR_URL} && \
    echo "${OPENRAM_TAR_HASH}" | sha256sum -c && \
    tar -xzf ${OPENRAM_TAR_NAME} && \
    mv OpenRAM-${OPENRAM_COMMIT} /opt/openram && \
    rm ${OPENRAM_TAR_NAME} && \
    python3 -m pip install --no-cache-dir numpy scipy scikit-learn
ENV OPENRAM_HOME=/opt/openram/compiler
ENV OPENRAM_TECH=/opt/openram/technology

COPY envs/hardening/platform/nangate45/sram_1rw1r_32_128_8_freepdk45.py /tmp/sram_1rw1r_32_128_8_freepdk45.py
RUN mkdir -p /opt/pdks/nangate45/sram && \
    PYTHONPATH=${OPENRAM_HOME} python3 /opt/openram/sram_compiler.py /tmp/sram_1rw1r_32_128_8_freepdk45.py && \
    find /opt/pdks/nangate45/sram -maxdepth 1 -type f \
      ! -name 'sram_1rw1r_32_128_8_freepdk45.lef' \
      ! -name 'sram_1rw1r_32_128_8_freepdk45_TT_1p1V_25C.lib' \
      ! -name 'sram_1rw1r_32_128_8_freepdk45.v' \
      ! -name 'sram_1rw1r_32_128_8_freepdk45.gds' \
      ! -name 'sram_1rw1r_32_128_8_freepdk45.sp' \
      -delete && \
    find /opt/pdks/nangate45/sram -type f -exec chmod 644 {} + && \
    rm /tmp/sram_1rw1r_32_128_8_freepdk45.py

USER dev
ENTRYPOINT ["/usr/bin/dumb-init", "--"]


