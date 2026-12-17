#!/usr/bin/env bash
# Preflight environment probe for PyTorch + CUDA on PARAM Rudra (read-only).
# Checks available modules and optionally runs a 1-GPU compute-node verification probe.
set -euo pipefail

echo "=== Available Python / CUDA / Conda / PyTorch modules ==="
module avail cuda python conda anaconda pytorch 2>&1 || true

echo ""
echo "=== Login-node python3 check (no GPU expected on login node) ==="
for p in python3 python; do
  if command -v "$p" >/dev/null 2>&1; then
    echo "$p -> $(command -v "$p") ($("$p" --version 2>&1))"
    "$p" -c "
for pkg in ('torch','numpy','pandas','sklearn','joblib'):
    try:
        m = __import__(pkg)
        print('  OK', pkg, getattr(m, '__version__', ''))
    except Exception as e:
        print('  MISSING', pkg, e)
" || true
  fi
done

echo ""
echo "To probe actual CUDA hardware & PyTorch on a GPU compute node (rdgpu*), run:"
echo "  srun --account=cdacd --qos=chuk_delhi --partition=gpu --nodes=1 --ntasks=1 --cpus-per-task=2 --gres=gpu:1 --time=00:05:00 bash -c 'module load cuda/12.3 2>/dev/null || true; nvidia-smi -L; python3 -c \"import torch; print(torch.__version__, torch.version.cuda, torch.cuda.is_available(), torch.cuda.get_device_name(0) if torch.cuda.is_available() else None)\"'"
