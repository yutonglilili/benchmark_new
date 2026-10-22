"""Convert camera buffers on their source device before one host transfer."""
import numpy as np


def rgb_host(value):
    rgb = value[..., :3]
    if getattr(rgb, 'is_cuda', False):
        import torch
        if rgb.dtype != torch.uint8:
            maximum = torch.where(torch.isnan(rgb), -torch.inf, rgb).amax()
            scale = torch.where(maximum <= 1, 255., 1.)
            rgb = (rgb * scale).clamp(0, 255).to(torch.uint8)
        return rgb.contiguous().detach().cpu().numpy()
    if hasattr(rgb, 'detach'):
        rgb = rgb.detach().cpu().numpy()
    rgb = np.asarray(rgb)
    if rgb.dtype != np.uint8:
        scale = 255.0 if np.nanmax(rgb) <= 1.0 else 1.0
        rgb = np.clip(rgb * scale, 0, 255).astype(np.uint8)
    return rgb


def depth_host(value):
    if getattr(value, 'is_cuda', False):
        import torch
        depth = value.to(torch.float32)
        finite = torch.isfinite(depth)
        maximum = torch.where(finite, depth, -torch.inf).amax()
        depth = torch.where(torch.isposinf(depth) & finite.any(), maximum, depth)
        depth = torch.where(torch.isneginf(depth), torch.nan, depth)
        if depth.ndim == 2:
            depth = depth[..., None]
        return depth.contiguous().detach().cpu().numpy()
    if hasattr(value, 'detach'):
        value = value.detach().cpu().numpy()
    depth = np.array(value, dtype=np.float32, copy=True)
    finite = depth[np.isfinite(depth)]
    if finite.size:
        depth[np.isposinf(depth)] = finite.max()
    depth[np.isneginf(depth)] = np.nan
    return depth[..., None] if depth.ndim == 2 else depth
