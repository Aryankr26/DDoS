#!/bin/bash
set -u

printf '%s\n' '=== identity ==='
hostname
whoami
printf 'HOME=%s SCRATCH=%s TMPDIR=%s\n' \
  "${HOME:-}" "${SCRATCH:-}" "${TMPDIR:-}"

printf '%s\n' '=== modules ==='
if type module >/dev/null 2>&1; then
  module avail 2>&1
  module load compiler/gcc/12.3 compiler/openmpi/4.1.5
  for command_name in g++ mpicxx mpirun; do
    command -v "$command_name" || true
  done
  mpicxx --showme:version 2>&1 || true
else
  echo 'module command is not available in this shell'
fi

printf '%s\n' '=== Slurm partition and launch support ==='
sinfo -o '%P|%a|%l|%D|%c|%m|%G' 2>&1 || true
srun --mpi=list 2>&1 || true

printf '%s\n' '=== QOS and account ==='
sacctmgr -nP show qos where name=chuk_delhi \
  format=Name,MaxWall,MaxTRESPerJob,MaxTRESPerUser,GrpTRES 2>&1 || true
sacctmgr -nP show assoc where user="${USER:-}" \
  format=User,Account,QOS,MaxTRES,MaxTRESPerJob,GrpTRES,MaxWall 2>&1 || true

printf '%s\n' '=== storage visibility ==='
ls -ld /scratch "/scratch/${USER:-unknown}" "${HOME:-/nonexistent}" 2>&1 || true
df -h /scratch "${HOME:-/nonexistent}" 2>&1 || true
find /scratch -maxdepth 2 -type d -writable -print 2>/dev/null | head -40

printf '%s\n' '=== login-node GPU visibility (may be absent) ==='
if command -v nvidia-smi >/dev/null 2>&1; then
  nvidia-smi -L
else
  echo 'nvidia-smi is not available in this shell'
fi
