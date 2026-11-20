# CP2K resources on Daint Alps GH200 — nodes, MPI ranks, CPUs, OpenMP and GPUs

For a first scaling test use one node. The CSCS Daint OpenBLAS example reserves
8 CPUs per MPI rank and uses 32 ranks per node. Its script sets 7 OpenMP threads
per rank, leaving one CPU for OpenBLAS. The four GH200 GPUs are shared by eight
ranks each through MPS. Verify the selected AiiDA Code, uenv, launcher, socket
binding and GPU-aware MPI with inspect_cp2k_resources. A different wrapper or
BLAS build can change the effective thread count. The script and the local Code
are distinct sources. Compare the same SCF steps or force evaluations on one and
two nodes, including elapsed time and node-hours, before choosing production
resources. Atom count alone does not determine scaling.

[CSCS CP2K on Daint](https://docs.cscs.ch/software/sciapps/cp2k/#running-on-daint)
