#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
StarContract V10.0 - Multi-Node Articulated HD 3D Pet Sculptor & GLB Builder
Generates 16 articulated glTF 2.0 (.glb) 3D models (4 species x 4 stages) with separate
rigged scene nodes:
  - Body (torso, sitting front legs, hind haunches, paws, collar, golden bell)
  - Head (pivot at neck [0, 0.58, 0.08] for natural head tilting, nodding & cursor look-at!)
  - Tail (pivot at hip [0, -0.48, -0.36] behind wings for natural tail wagging!)
  - WingLeft & WingRight (pivots at shoulders [±0.20, 0.06, -0.22] for wing flapping!)
  - Halo (pivot at [0, 0.36, -0.56] for celestial halo rotation!)
Also outputs `src/models/models_bundle.js` so `GLTFLoader` works both via HTTP and `file://`.
"""

import os
import io
import json
import math
import struct
import base64
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

# ============================================================================
# 1. SMOOTH 3D MESH, SPLINE & VERTEX AO ENGINE
# ============================================================================

def compute_vertex_normals(verts, faces):
    normals = np.zeros_like(verts, dtype=np.float32)
    if len(faces) == 0:
        return normals
    v0 = verts[faces[:, 0]]
    v1 = verts[faces[:, 1]]
    v2 = verts[faces[:, 2]]
    fn = np.cross(v1 - v0, v2 - v0)
    np.add.at(normals, faces[:, 0], fn)
    np.add.at(normals, faces[:, 1], fn)
    np.add.at(normals, faces[:, 2], fn)
    lengths = np.linalg.norm(normals, axis=1, keepdims=True)
    return (normals / np.maximum(lengths, 1e-8)).astype(np.float32)


def make_uv_ellipsoid(rx=1.0, ry=1.0, rz=1.0, nu=84, nv=68, deform_fn=None, ao_fn=None):
    us = np.linspace(0.0, 1.0, nu + 1, dtype=np.float32)
    vs = np.linspace(0.0, 1.0, nv + 1, dtype=np.float32)
    U, V = np.meshgrid(us, vs)

    phi = (U - 0.5) * (2.0 * math.pi)
    theta = V * math.pi

    x = np.sin(theta) * np.sin(phi) * rx
    y = np.cos(theta) * ry
    z = np.sin(theta) * np.cos(phi) * rz

    verts = np.stack([x, y, z], axis=-1).reshape(-1, 3).astype(np.float32)
    uvs = np.stack([U, V], axis=-1).reshape(-1, 2).astype(np.float32)

    if deform_fn is not None:
        verts, uvs = deform_fn(verts, uvs)

    faces = []
    for j in range(nv):
        for i in range(nu):
            p00 = j * (nu + 1) + i
            p10 = p00 + 1
            p01 = (j + 1) * (nu + 1) + i
            p11 = p01 + 1
            faces.append([p00, p01, p10])
            faces.append([p10, p01, p11])
    faces = np.array(faces, dtype=np.int32)
    normals = compute_vertex_normals(verts, faces)
    ao = np.ones(len(verts), dtype=np.float32) if ao_fn is None else ao_fn(verts, normals)
    return verts, normals, uvs, ao.astype(np.float32), faces


def transform_mesh(mesh, scale=(1, 1, 1), rot_xyz=(0, 0, 0), translate=(0, 0, 0)):
    verts, normals, uvs, ao, faces = mesh
    v = verts.copy() * np.array(scale, dtype=np.float32)
    rx, ry, rz = rot_xyz
    if rx != 0:
        c, s = math.cos(rx), math.sin(rx)
        v = v @ np.array([[1, 0, 0], [0, c, -s], [0, s, c]], dtype=np.float32).T
    if ry != 0:
        c, s = math.cos(ry), math.sin(ry)
        v = v @ np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]], dtype=np.float32).T
    if rz != 0:
        c, s = math.cos(rz), math.sin(rz)
        v = v @ np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]], dtype=np.float32).T
    v += np.array(translate, dtype=np.float32)
    n = compute_vertex_normals(v, faces)
    return v, n, uvs.copy(), ao.copy(), faces.copy()


def merge_meshes(mesh_list):
    all_v, all_n, all_uv, all_ao, all_f = [], [], [], [], []
    offset = 0
    for v, n, uv, ao, f in mesh_list:
        if len(v) == 0:
            continue
        all_v.append(v)
        all_n.append(n)
        all_uv.append(uv)
        all_ao.append(ao)
        all_f.append(f + offset)
        offset += len(v)
    return (
        np.vstack(all_v).astype(np.float32),
        np.vstack(all_n).astype(np.float32),
        np.vstack(all_uv).astype(np.float32),
        np.concatenate(all_ao).astype(np.float32),
        np.vstack(all_f).astype(np.int32),
    )


def make_spline_tube(control_pts, radii, nu=22, nv=32, uv_const=(0.05, 0.05), scale_z=1.0, ao_val=1.0):
    from scipy.interpolate import make_interp_spline
    pts = np.array(control_pts, dtype=np.float32)
    rads = np.array(radii, dtype=np.float32)
    t_ctrl = np.linspace(0, 1, len(pts))
    t_eval = np.linspace(0, 1, nv)
    k = min(3, len(pts) - 1)
    s_xyz = make_interp_spline(t_ctrl, pts, k=k)(t_eval)
    s_r = make_interp_spline(t_ctrl, rads, k=k)(t_eval)

    cap_n = 5
    centers, rad_list = [], []
    t0 = s_xyz[1] - s_xyz[0]
    t0 /= (np.linalg.norm(t0) + 1e-8)
    for c in range(cap_n, 0, -1):
        a = (c / cap_n) * (math.pi / 2)
        centers.append(s_xyz[0] - t0 * math.sin(a) * s_r[0] * 0.65)
        rad_list.append(max(1e-4, math.cos(a) * s_r[0]))
    for i in range(nv):
        centers.append(s_xyz[i])
        rad_list.append(max(1e-4, s_r[i]))
    t1 = s_xyz[-1] - s_xyz[-2]
    t1 /= (np.linalg.norm(t1) + 1e-8)
    for c in range(1, cap_n + 1):
        a = (c / cap_n) * (math.pi / 2)
        centers.append(s_xyz[-1] + t1 * math.sin(a) * s_r[-1] * 0.75)
        rad_list.append(max(1e-4, math.cos(a) * s_r[-1]))

    centers = np.array(centers, dtype=np.float32)
    rad_arr = np.array(rad_list, dtype=np.float32)
    m = len(centers)

    tangents = np.zeros_like(centers)
    tangents[1:-1] = centers[2:] - centers[:-2]
    tangents[0] = centers[1] - centers[0]
    tangents[-1] = centers[-1] - centers[-2]
    tangents /= (np.linalg.norm(tangents, axis=1, keepdims=True) + 1e-8)

    normals = np.zeros_like(centers)
    binormals = np.zeros_like(centers)
    up = np.array([0.0, 0.0, 1.0], dtype=np.float32)
    if abs(np.dot(tangents[0], up)) > 0.9:
        up = np.array([0.0, 1.0, 0.0], dtype=np.float32)
    b0 = np.cross(tangents[0], up)
    b0 /= (np.linalg.norm(b0) + 1e-8)
    normals[0] = np.cross(b0, tangents[0])
    binormals[0] = b0

    for i in range(1, m):
        b = np.cross(tangents[i], normals[i - 1])
        if np.linalg.norm(b) < 1e-5:
            normals[i] = normals[i - 1]
            binormals[i] = binormals[i - 1]
        else:
            b /= np.linalg.norm(b)
            n = np.cross(b, tangents[i])
            normals[i] = n / (np.linalg.norm(n) + 1e-8)
            binormals[i] = b

    verts = []
    for i in range(m):
        for j in range(nu + 1):
            ang = (j / nu) * 2.0 * math.pi
            ca, sa = math.cos(ang), math.sin(ang)
            pt = centers[i] + rad_arr[i] * (ca * normals[i] * scale_z + sa * binormals[i])
            verts.append(pt)
    verts = np.array(verts, dtype=np.float32)
    uvs = np.full((len(verts), 2), uv_const, dtype=np.float32)
    ao = np.full(len(verts), ao_val, dtype=np.float32)

    faces = []
    for i in range(m - 1):
        for j in range(nu):
            p00 = i * (nu + 1) + j
            p10 = p00 + 1
            p01 = (i + 1) * (nu + 1) + j
            p11 = p01 + 1
            faces.append([p00, p01, p10])
            faces.append([p10, p01, p11])
    faces = np.array(faces, dtype=np.int32)
    v_normals = compute_vertex_normals(verts, faces)
    return verts, v_normals, uvs, ao, faces


# ============================================================================
# 2. ARTICULATED PART SCULPTORS (HEAD, BODY, TAIL, WINGS, HALO)
# ============================================================================

HEAD_RX = 0.65
HEAD_RY = 0.60
HEAD_RZ = 0.62
UV_SCALE = 0.42

def eval_head_shape(nx, ny, nz):
    widen = 1.0 - 0.045 * ny + 0.025 * math.cos(ny * math.pi * 0.5)
    x_o = nx * HEAD_RX * widen
    y_o = ny * HEAD_RY
    z_o = nz * HEAD_RZ * (1.0 - 0.02 * ny)
    if nz > 0:
        snout = 0.055 * math.exp(-((x_o / 0.20) ** 2 + ((y_o + 0.10) / 0.13) ** 2))
        z_o += snout * (nz ** 0.5)
    return x_o, y_o, z_o


def get_head_surface_z(x_q, y_q):
    ny = np.clip(y_q / HEAD_RY, -0.98, 0.98)
    widen = 1.0 - 0.045 * ny + 0.025 * math.cos(ny * math.pi * 0.5)
    nx = np.clip(x_q / (HEAD_RX * widen), -0.98, 0.98)
    nz = math.sqrt(max(0.01, 1.0 - nx * nx - ny * ny))
    _, _, z_o = eval_head_shape(nx, ny, nz)
    return z_o


def build_head_node_mesh(species, stage):
    """Build the complete Head node mesh in local Head coordinates (pivot at neck [0,0,0], head center at [0,0,0])."""
    parts = []

    def deform(verts, uvs):
        v = verts.copy()
        uv = uvs.copy()
        for i in range(len(v)):
            nx, ny, nz = v[i]
            x_o, y_o, z_o = eval_head_shape(nx, ny, nz)
            v[i] = [x_o, y_o, z_o]
            if nz >= 0.05:
                u_f = 0.40 + x_o * UV_SCALE
                v_f = 0.45 - y_o * UV_SCALE
                if nz < 0.22:
                    w = (nz - 0.05) / 0.17
                    uv[i] = [0.05 * (1 - w) + u_f * w, 0.05 * (1 - w) + v_f * w]
                else:
                    uv[i] = [np.clip(u_f, 0.02, 0.74), np.clip(v_f, 0.02, 0.86)]
            else:
                uv[i] = [0.05, 0.05]
        return v, uv

    def head_ao(verts, normals):
        ny = verts[:, 1] / HEAD_RY
        ao = np.ones(len(verts), dtype=np.float32)
        low_mask = ny < -0.40
        ao[low_mask] = 1.0 - 0.22 * np.clip((-ny[low_mask] - 0.40) / 0.60, 0.0, 1.0) ** 1.3
        return ao

    parts.append(make_uv_ellipsoid(1.0, 1.0, 1.0, nu=48, nv=36, deform_fn=deform, ao_fn=head_ao))

    # Ears
    for side in [-1, 1]:
        if species == 'tiger':
            def tiger_ear_def(verts, uvs):
                v = verts.copy()
                uv = uvs.copy()
                for i in range(len(v)):
                    nx, ny, nz = v[i]
                    dish = 0.05 * math.exp(-(nx * nx + ny * ny) / 0.48) if nz > 0 else 0.0
                    v[i] = [nx * 0.25, ny * 0.25, nz * 0.12 - dish]
                    uv[i] = [0.88 + nx * 0.075, 0.15 - ny * 0.075] if nz > 0.05 else [0.05, 0.05]
                return v, uv
            em = make_uv_ellipsoid(1, 1, 1, nu=24, nv=18, deform_fn=tiger_ear_def)
            parts.append(transform_mesh(em, rot_xyz=(0.06, -side * 0.14, -side * 0.42), translate=(side * 0.46, 0.46, -0.02)))

        elif species == 'bunny':
            def bunny_ear_def(verts, uvs):
                v = verts.copy()
                uv = uvs.copy()
                for i in range(len(v)):
                    nx, ny, nz = v[i]
                    t = (ny + 1.0) * 0.5
                    w_prof = math.sin(max(0.08, min(0.96, t)) * math.pi * 0.88) * (0.88 + 0.22 * math.sin(t * math.pi))
                    hollow = 0.045 * (1.0 - (nx / 0.7) ** 2) * math.sin(t * math.pi) if (nz > 0 and abs(nx) < 0.7) else 0.0
                    x_o = nx * 0.20 * w_prof
                    y_o = (t - 0.06) * 0.82
                    z_o = nz * 0.11 - hollow + 0.05 * (t ** 2)
                    if side == 1 and t > 0.54:
                        b = (t - 0.54) / 0.46
                        y_o -= 0.12 * (b ** 2)
                        z_o += 0.12 * (b ** 1.6)
                        x_o += 0.06 * (b ** 1.5)
                    v[i] = [x_o, y_o, z_o]
                    uv[i] = [0.88 + nx * 0.075, 0.26 - t * 0.22] if nz > 0.05 else [0.05, 0.05]
                return v, uv
            em = make_uv_ellipsoid(1, 1, 1, nu=26, nv=20, deform_fn=bunny_ear_def)
            parts.append(transform_mesh(em, rot_xyz=(0.08, -side * 0.08, -side * 0.16), translate=(side * 0.25, 0.48, 0.02)))

        else:
            def cat_dog_ear_def(verts, uvs):
                v = verts.copy()
                uv = uvs.copy()
                for i in range(len(v)):
                    nx, ny, nz = v[i]
                    t = (ny + 1.0) * 0.5
                    w_prof = (1.0 - 0.60 * (t ** 1.35)) * math.sin(max(0.08, min(0.98, t)) * math.pi * 0.86 + 0.18)
                    width = (0.32 if species == 'cat' else 0.29) * w_prof
                    height = 0.56 if species == 'cat' else 0.54
                    thick = 0.13 * (1.0 - 0.48 * t)
                    hollow = 0.048 * (1.0 - (nx / 0.68) ** 2) * math.sin(t * math.pi) if (nz > 0 and abs(nx) < 0.68) else 0.0
                    v[i] = [nx * width, (t - 0.16) * height, nz * thick - hollow + 0.03 * (t ** 2)]
                    uv[i] = [0.88 + nx * (1.0 - 0.45 * t) * 0.075, 0.26 - t * 0.22] if nz > 0.05 else [0.05, 0.05]
                return v, uv
            rot = (0.10 if species == 'cat' else 0.14, -side * 0.12, -side * (0.28 if species == 'cat' else 0.24))
            em = make_uv_ellipsoid(1, 1, 1, nu=24, nv=18, deform_fn=cat_dog_ear_def)
            parts.append(transform_mesh(em, rot_xyz=rot, translate=(side * 0.36, 0.42, 0.02)))

    # 3D Button Nose
    nz = get_head_surface_z(0.0, -0.075)
    nose = make_uv_ellipsoid(0.038, 0.028, 0.028, nu=14, nv=10,
                             deform_fn=lambda v, u: (v, np.full_like(u, [0.88, 0.40])))
    parts.append(transform_mesh(nose, translate=(0.0, -0.075, nz + 0.010)))

    # Top Hair Tufts
    parts.append(make_spline_tube(
        [[0.0, 0.56, 0.08], [0.03, 0.66, 0.12], [0.08, 0.72, 0.14]],
        [0.045, 0.050, 0.010], nu=10, nv=12, uv_const=(0.05, 0.05)
    ))
    parts.append(make_spline_tube(
        [[-0.02, 0.56, 0.06], [-0.06, 0.63, 0.09], [-0.11, 0.67, 0.10]],
        [0.034, 0.038, 0.008], nu=10, nv=12, uv_const=(0.05, 0.05)
    ))

    # Tiger & Cat Cheek Fur Tufts
    if species in ('tiger', 'cat'):
        for side in [-1, 1]:
            n_t = 2 if species == 'tiger' else 1
            for idx in range(n_t):
                ty = -0.12 - idx * 0.08
                uv_c = (0.88, 0.68) if species == 'tiger' else (0.05, 0.05)
                parts.append(make_spline_tube(
                    [[side * 0.58, ty, 0.10], [side * 0.69, ty - 0.01, 0.08], [side * 0.75, ty - 0.03, 0.05]],
                    [0.052, 0.038, 0.008], nu=10, nv=12, uv_const=uv_c
                ))

    # Stage >= 2 Royal Starlight Crown attached to Head node!
    if stage >= 2:
        crown_pts = []
        for k in range(37):
            ang = (k / 36.0) * 2.0 * math.pi
            cx = math.sin(ang) * 0.18
            cz = 0.04 + math.cos(ang) * 0.18
            cy = 0.64 + 0.055 * (max(0.0, math.cos(ang * 2.5)) ** 1.5)
            crown_pts.append([cx, cy, cz])
        parts.append(make_spline_tube(crown_pts, [0.030] * 37, nu=10, nv=24, uv_const=(0.88, 0.92)))

        c_gem = make_uv_ellipsoid(0.046, 0.064, 0.038, nu=12, nv=10,
                                  deform_fn=lambda v, u: (v, np.full_like(u, [0.88, 0.80])))
        parts.append(transform_mesh(c_gem, translate=(0.0, 0.67, 0.24)))

    return merge_meshes(parts)


def build_body_node_mesh(species, stage):
    """Build the sitting Body, Front Legs, Hind Haunches, Paws, Collar & Bell."""
    parts = []

    def torso_def(verts, uvs):
        v = verts.copy()
        uv = uvs.copy()
        for i in range(len(v)):
            nx, ny, nz = v[i]
            t = (ny + 1.0) * 0.5
            w = 0.45 * (1.0 - 0.25 * (t ** 1.2)) + 0.04 * math.sin(t * math.pi)
            x_o = nx * w * 1.04
            y_o = -0.68 + t * 0.84
            z_o = nz * w * 0.94 + 0.04 * math.sin(t * math.pi)
            v[i] = [x_o, y_o, z_o]

            if nz >= 0.10:
                tu = 0.40 + (x_o / 0.48) * 0.26
                tv = 0.94 - (t - 0.5) * 0.08
                uv[i] = [np.clip(tu, 0.05, 0.74), np.clip(tv, 0.88, 0.99)]
            else:
                uv[i] = [0.05, 0.05]
        return v, uv

    def torso_ao(verts, normals):
        ao = np.ones(len(verts), dtype=np.float32)
        y = verts[:, 1]
        ao[y > -0.05] *= (1.0 - 0.24 * np.clip((y[y > -0.05] + 0.05) / 0.22, 0.0, 1.0))
        ao[y < -0.48] *= (1.0 - 0.22 * np.clip((-0.48 - y[y < -0.48]) / 0.20, 0.0, 1.0))
        return ao

    parts.append(make_uv_ellipsoid(1, 1, 1, nu=36, nv=28, deform_fn=torso_def, ao_fn=torso_ao))

    for side in [-1, 0, 1]:
        ruff = make_uv_ellipsoid(0.13 if side == 0 else 0.10, 0.09, 0.09, nu=12, nv=10,
                                 deform_fn=lambda v, u: (v, np.full_like(u, [0.88, 0.68])))
        parts.append(transform_mesh(ruff, translate=(side * 0.10, 0.02 + abs(side) * 0.02, 0.36 - abs(side) * 0.03)))

    c_pts = [[math.sin(k / 36.0 * 2 * math.pi) * 0.34, 0.14 - 0.03 * math.cos(k / 36.0 * 2 * math.pi), math.cos(k / 36.0 * 2 * math.pi) * 0.33] for k in range(37)]
    parts.append(make_spline_tube(c_pts, [0.046] * 37, nu=10, nv=24, uv_const=(0.88, 0.40)))

    bell = make_uv_ellipsoid(0.102, 0.102, 0.102, nu=16, nv=12,
                             deform_fn=lambda v, u: (v, np.full_like(u, [0.88, 0.92])))
    parts.append(transform_mesh(bell, translate=(0.0, 0.06, 0.40)))

    for side in [-1, 1]:
        f_leg_pts = [
            [side * 0.24, -0.06, 0.18],
            [side * 0.22, -0.34, 0.24],
            [side * 0.20, -0.60, 0.28],
        ]
        parts.append(make_spline_tube(f_leg_pts, [0.130, 0.110, 0.115], nu=14, nv=14, uv_const=(0.05, 0.05), ao_val=0.96))

        fpaw = make_uv_ellipsoid(0.130, 0.092, 0.150, nu=16, nv=12,
                                 deform_fn=lambda v, u: (v, np.full_like(u, [0.88, 0.68])))
        parts.append(transform_mesh(fpaw, rot_xyz=(0, -side * 0.08, 0), translate=(side * 0.20, -0.63, 0.33)))

        for b_i in [-1, 0, 1]:
            bean = make_uv_ellipsoid(0.020, 0.026, 0.018, nu=8, nv=8,
                                     deform_fn=lambda v, u: (v, np.full_like(u, [0.88, 0.54])))
            parts.append(transform_mesh(bean, translate=(side * 0.20 + b_i * 0.036, -0.63, 0.47 - abs(b_i) * 0.012)))

        haunch = make_uv_ellipsoid(0.21, 0.25, 0.25, nu=16, nv=12,
                                   deform_fn=lambda v, u: (v, np.full_like(u, [0.05, 0.05])),
                                   ao_fn=lambda v, n: np.full(len(v), 0.92, dtype=np.float32))
        parts.append(transform_mesh(haunch, translate=(side * 0.31, -0.44, -0.02)))

        hpaw = make_uv_ellipsoid(0.145, 0.100, 0.19, nu=16, nv=12,
                                 deform_fn=lambda v, u: (v, np.full_like(u, [0.88, 0.68])))
        parts.append(transform_mesh(hpaw, rot_xyz=(0, -side * 0.28, 0), translate=(side * 0.38, -0.62, 0.16)))

    return merge_meshes(parts)


def build_tail_node_mesh(species, stage):
    """Build Tail in local Tail coordinates (pivot at [0, -0.48, -0.38], behind the wings!)."""
    parts = []
    if species == 'bunny':
        puff_tail = make_uv_ellipsoid(0.20, 0.20, 0.20, nu=14, nv=12,
                                      deform_fn=lambda v, u: (v, np.full_like(u, [0.88, 0.68])))
        parts.append(transform_mesh(puff_tail, translate=(0.24, 0.04, -0.06)))
    elif species == 'dog':
        parts.append(make_spline_tube(
            [[0.0, 0.0, 0.0], [0.32, 0.18, -0.08], [0.46, 0.48, -0.06], [0.34, 0.68, -0.02]],
            [0.090, 0.155, 0.170, 0.095], nu=14, nv=18, uv_const=(0.05, 0.05)
        ))
    else:
        n_tails = 2 if (species == 'cat' and stage >= 3) else 1
        for tidx in range(n_tails):
            sp = (-1 if tidx == 0 else 1) if n_tails == 2 else 1
            parts.append(make_spline_tube(
                [[sp * 0.06, 0.0, 0.0], [sp * 0.38, 0.18, -0.08], [sp * 0.56, 0.52, -0.08], [sp * 0.48, 0.84, -0.04]],
                [0.080, 0.135, 0.160, 0.090], nu=14, nv=18, uv_const=(0.05, 0.05)
            ))
    return merge_meshes(parts)


def build_wing_node_mesh(side, stage):
    """Build Left (-1) or Right (+1) Wing in local shoulder pivot coordinates [side*0.20, 0.06, -0.22]."""
    parts = []
    n_feathers = 5 if stage >= 4 else 4
    for f_i in range(n_feathers):
        span = 0.90 - f_i * 0.10
        base_y = -f_i * 0.06
        mid_y = base_y + 0.15 - f_i * 0.04
        tip_y = mid_y + 0.20 - f_i * 0.05
        f_pts = [
            [0.0, base_y, 0.0],
            [side * span * 0.48, mid_y, -0.04],
            [side * span * 0.85, tip_y * 0.85, -0.06],
            [side * span, tip_y, -0.08],
        ]
        parts.append(make_spline_tube(
            f_pts, [0.068, 0.112, 0.092, 0.030], nu=10, nv=14,
            uv_const=(0.88, 0.80) if f_i % 2 == 0 else (0.88, 0.68),
            scale_z=0.45
        ))
    return merge_meshes(parts)


def build_halo_node_mesh():
    """Build Celestial Halo in local Halo pivot coordinates [0, 0.34, -0.56]."""
    parts = []
    halo_pts = [[math.cos(k / 48.0 * 2 * math.pi) * 1.02, math.sin(k / 48.0 * 2 * math.pi) * 1.02, 0.0] for k in range(49)]
    parts.append(make_spline_tube(halo_pts, [0.026] * 49, nu=10, nv=32, uv_const=(0.88, 0.92)))
    for s_ang in [0.15, 0.42, 0.58, 0.85]:
        ang = s_ang * math.pi
        star = make_uv_ellipsoid(0.055, 0.055, 0.040, nu=10, nv=8,
                                 deform_fn=lambda v, u: (v, np.full_like(u, [0.88, 0.92])))
        parts.append(transform_mesh(star, translate=(math.cos(ang) * 1.02, math.sin(ang) * 1.02, 0.02)))
    return merge_meshes(parts)


# ============================================================================
# 3. 1024P STUDIO TEXTURE GENERATOR
# ============================================================================

def composite_soft_layer(base_img, rgb_color, draw_mask_fn, blur_radius=18):
    w, h = base_img.size
    alpha = Image.new('L', (w, h), 0)
    adraw = ImageDraw.Draw(alpha)
    draw_mask_fn(adraw)
    if blur_radius > 0:
        alpha = alpha.filter(ImageFilter.GaussianBlur(radius=blur_radius))
    layer = Image.new('RGBA', (w, h), rgb_color + (0,))
    layer.putalpha(alpha)
    return Image.alpha_composite(base_img, layer)


def generate_studio_texture(species, stage, size=1024):
    palettes = {
        'cat': {
            'coat': (255, 250, 246) if stage < 3 else ((242, 249, 255) if stage == 3 else (255, 252, 240)),
            'patch': (252, 202, 226) if stage < 3 else ((186, 230, 253) if stage == 3 else (254, 240, 158)),
            'pink': (252, 148, 184),
            'nose': (244, 114, 182),
            'lash': (35, 25, 66),
            'cream': (255, 255, 255),
            'crystal': (56, 189, 248),
            'gold': (251, 191, 36),
            'eye_top': (23, 37, 84),
            'eye_mid': (2, 132, 199),
            'eye_bot': (110, 231, 183),
        },
        'dog': {
            'coat': (248, 178, 72) if stage < 4 else (252, 198, 52),
            'patch': (234, 138, 35),
            'pink': (252, 152, 175),
            'nose': (38, 26, 20),
            'lash': (45, 24, 12),
            'cream': (255, 253, 246),
            'crystal': (56, 189, 248),
            'gold': (251, 191, 36),
            'eye_top': (50, 20, 6),
            'eye_mid': (146, 64, 14),
            'eye_bot': (251, 191, 36),
        },
        'tiger': {
            'coat': (252, 158, 64) if stage < 4 else (246, 248, 255),
            'patch': (234, 88, 12),
            'pink': (252, 152, 180),
            'nose': (244, 114, 182),
            'lash': (32, 24, 40),
            'cream': (255, 255, 255),
            'crystal': (249, 115, 22) if stage < 4 else (129, 140, 248),
            'gold': (251, 191, 36),
            'eye_top': (67, 20, 7) if stage < 4 else (30, 27, 75),
            'eye_mid': (217, 119, 6) if stage < 4 else (79, 70, 229),
            'eye_bot': (254, 240, 138),
        },
        'bunny': {
            'coat': (255, 248, 252) if stage < 3 else (250, 245, 255),
            'patch': (252, 205, 232),
            'pink': (251, 146, 185),
            'nose': (244, 114, 182),
            'lash': (59, 7, 100),
            'cream': (255, 255, 255),
            'crystal': (192, 132, 252),
            'gold': (251, 191, 36),
            'eye_top': (80, 7, 36),
            'eye_mid': (219, 39, 119),
            'eye_bot': (253, 164, 175),
        }
    }
    pal = palettes.get(species, palettes['cat'])

    img = Image.new('RGBA', (size, size), pal['coat'] + (255,))

    def to_px(x_3d, y_3d):
        u = 0.40 + x_3d * UV_SCALE
        v = 0.45 - y_3d * UV_SCALE
        return int(u * size), int(v * size)

    if species in ('cat', 'bunny'):
        def draw_patches(adraw):
            for side in [-1, 1]:
                px, py = to_px(side * 0.36, 0.26)
                adraw.ellipse([px - 120, py - 105, px + 120, py + 105], fill=185)
        img = composite_soft_layer(img, pal['patch'], draw_patches, blur_radius=30)

        draw = ImageDraw.Draw(img, 'RGBA')
        fx, fy = to_px(0.0, 0.20)
        draw.polygon([(fx, fy - 18), (fx + 6, fy - 5), (fx + 18, fy), (fx + 6, fy + 5),
                      (fx, fy + 18), (fx - 6, fy + 5), (fx - 18, fy), (fx - 6, fy - 5)],
                     fill=pal['gold'] + (255,))
        for side in [-1, 1]:
            bx, by = to_px(side * 0.25, 0.15)
            draw.arc([bx - 20, by - 9, bx + 20, by + 11], start=200, end=340, fill=pal['lash'] + (140,), width=4)

    elif species == 'dog':
        def draw_dog_mask(adraw):
            for side in [-1, 1]:
                cx, cy = to_px(side * 0.26, -0.14)
                adraw.ellipse([cx - 125, cy - 100, cx + 125, cy + 110], fill=255)
            mx, my = to_px(0.0, -0.16)
            adraw.ellipse([mx - 135, my - 100, mx + 135, my + 120], fill=255)
        img = composite_soft_layer(img, pal['cream'], draw_dog_mask, blur_radius=15)

        draw = ImageDraw.Draw(img, 'RGBA')
        for side in [-1, 1]:
            bx, by = to_px(side * 0.20, 0.16)
            draw.ellipse([bx - 23, by - 13, bx + 23, by + 13], fill=pal['cream'] + (255,))

    elif species == 'tiger':
        def draw_tiger_mask(adraw):
            for side in [-1, 1]:
                cx, cy = to_px(side * 0.26, -0.14)
                adraw.ellipse([cx - 115, cy - 95, cx + 115, cy + 105], fill=255)
            mx, my = to_px(0.0, -0.16)
            adraw.ellipse([mx - 125, my - 95, mx + 125, my + 115], fill=255)
        img = composite_soft_layer(img, pal['cream'], draw_tiger_mask, blur_radius=14)

        draw = ImageDraw.Draw(img, 'RGBA')
        for side in [-1, 1]:
            bx, by = to_px(side * 0.20, 0.16)
            draw.ellipse([bx - 22, by - 12, bx + 22, by + 12], fill=pal['cream'] + (255,))

        scol = (49, 46, 129, 235) if stage >= 4 else (45, 28, 18, 235)
        wx, wy = to_px(0.0, 0.25)
        draw.line([(wx - 34, wy - 18), (wx + 34, wy - 18)], fill=scol, width=9)
        draw.line([(wx - 22, wy), (wx + 22, wy)], fill=scol, width=8)
        draw.line([(wx - 28, wy + 17), (wx + 28, wy + 17)], fill=scol, width=8)
        draw.line([(wx, wy - 18), (wx, wy + 17)], fill=scol, width=9)

        for side in [-1, 1]:
            for sy in [-0.03, -0.10]:
                p0 = to_px(side * 0.52, sy)
                p1 = to_px(side * 0.42, sy - 0.01)
                draw.line([p0, p1], fill=scol, width=8)

    def draw_blush_mask(adraw):
        for side in [-1, 1]:
            bx, by = to_px(side * 0.36, -0.10)
            adraw.ellipse([bx - 48, by - 30, bx + 48, by + 30], fill=195)
    img = composite_soft_layer(img, (251, 113, 133), draw_blush_mask, blur_radius=15)

    draw = ImageDraw.Draw(img, 'RGBA')
    for side in [-1, 1]:
        bx, by = to_px(side * 0.36, -0.10)
        for ox in [-9, 0, 9]:
            draw.line([(bx + ox - 3, by + 5), (bx + ox + 3, by - 5)], fill=(255, 255, 255, 220), width=3)

    for side in [-1, 1]:
        ex, ey = to_px(side * 0.25, -0.01)
        erx, ery = 46, 52

        draw.ellipse([ex - erx - 4, ey - ery - 6, ex + erx + 4, ey + ery + 3], fill=pal['lash'] + (255,))

        for dy in range(-ery, ery + 1):
            t_y = (dy + ery) / (2.0 * ery)
            if t_y < 0.48:
                u_t = t_y / 0.48
                col = tuple(int(pal['eye_top'][c] * (1 - u_t) + pal['eye_mid'][c] * u_t) for c in range(3))
            else:
                u_t = (t_y - 0.48) / 0.52
                col = tuple(int(pal['eye_mid'][c] * (1 - u_t) + pal['eye_bot'][c] * u_t) for c in range(3))
            dx = int(erx * math.sqrt(max(0.0, 1.0 - (dy / ery) ** 2)))
            draw.line([(ex - dx, ey + dy), (ex + dx, ey + dy)], fill=col + (255,))

        draw.ellipse([ex - 23, ey - 25, ex + 23, ey + 23], fill=pal['eye_top'] + (255,))
        draw.arc([ex - 33, ey - 28, ex + 33, ey + 38], start=25, end=155, fill=(255, 255, 255, 205), width=6)

        draw.ellipse([ex - 30, ey - 35, ex - 3, ey - 6], fill=(255, 255, 255, 255))
        draw.ellipse([ex + 9, ey + 11, ex + 25, ey + 27], fill=(255, 255, 255, 255))
        draw.ellipse([ex + 14, ey - 24, ex + 23, ey - 15], fill=(255, 255, 255, 255))

        draw.polygon([
            (ex + side * (erx - 4), ey - 20),
            (ex + side * (erx + 14), ey - 29),
            (ex + side * (erx + 2), ey - 5),
        ], fill=pal['lash'] + (255,))

    mx, my = to_px(0.0, -0.115)
    draw.chord([mx - 14, my - 2, mx + 14, my + 16], start=0, end=180, fill=(251, 113, 133, 255))
    for side in [-1, 1]:
        cx_m = mx + side * 15
        draw.arc([cx_m - 15, my - 12, cx_m + 15, my + 9], start=5, end=175, fill=pal['lash'] + (255,), width=6)

    def draw_torso_belly(adraw):
        bcx, bcy = int(0.40 * size), int(0.94 * size)
        adraw.ellipse([bcx - 135, bcy - 65, bcx + 135, bcy + 65], fill=255)
    img = composite_soft_layer(img, pal['cream'], draw_torso_belly, blur_radius=12)

    if species in ('cat', 'bunny'):
        def draw_ear_tip(adraw):
            adraw.rectangle([int(0.77 * size), 0, size, int(0.12 * size)], fill=215)
        img = composite_soft_layer(img, pal['patch'], draw_ear_tip, blur_radius=18)

    def draw_inner_ear_cup(adraw):
        ecx, ecy = int(0.88 * size), int(0.165 * size)
        adraw.ellipse([ecx - 48, ecy - 70, ecx + 48, ecy + 70], fill=245)
    inner_col = pal['cream'] if species == 'dog' else pal['pink']
    img = composite_soft_layer(img, inner_col, draw_inner_ear_cup, blur_radius=10)

    draw = ImageDraw.Draw(img, 'RGBA')
    swatches = [
        (0.40, pal['nose']),
        (0.54, pal['pink']),
        (0.68, pal['cream']),
        (0.80, pal['crystal']),
        (0.92, pal['gold']),
    ]
    for v_c, rgb in swatches:
        y0 = int(max(0, (v_c - 0.05) * size))
        y1 = int(min(size, (v_c + 0.05) * size))
        draw.rectangle([int(0.78 * size), y0, size, y1], fill=rgb + (255,))

    return img.convert('RGB')


# ============================================================================
# 4. MULTI-NODE ARTICULATED GLB EXPORTER & PREVIEW RENDERER
# ============================================================================

def build_articulated_nodes(species, stage):
    """Return list of (node_name, translation_xyz, mesh_tuple) for the articulated GLB."""
    nodes = [
        ("Body", [0.0, 0.0, 0.0], build_body_node_mesh(species, stage)),
        ("Head", [0.0, 0.58, 0.08], build_head_node_mesh(species, stage)),
        ("Tail", [0.0, -0.48, -0.38], build_tail_node_mesh(species, stage)),
    ]
    if stage >= 3:
        nodes.append(("WingLeft", [-0.20, 0.06, -0.22], build_wing_node_mesh(-1, stage)))
        nodes.append(("WingRight", [0.20, 0.06, -0.22], build_wing_node_mesh(1, stage)))
    if stage >= 4:
        nodes.append(("Halo", [0.0, 0.34, -0.56], build_halo_node_mesh()))
    return nodes


def export_articulated_glb(nodes_list, pil_img, out_path):
    """Export multi-node articulated glTF 2.0 (.glb) sharing 1 texture & 1 material."""
    def pad4(b, pad_byte=b'\x00'):
        rem = len(b) % 4
        return b + (pad_byte * (4 - rem) if rem else b'')

    gltf_nodes = [{"name": "HD_Pet_Root", "children": list(range(1, len(nodes_list) + 1))}]
    gltf_meshes = []
    accessors = []
    buffer_views = []
    bin_chunks = []
    cur_offset = 0

    for idx, (n_name, trans, mesh) in enumerate(nodes_list):
        verts, normals, uvs, ao, faces = mesh
        assert len(verts) < 65535, f"Node {n_name} exceeds uint16 index limit: {len(verts)}"
        verts = np.ascontiguousarray(verts, dtype=np.float32)
        normals = np.ascontiguousarray(normals, dtype=np.float32)
        uvs = np.ascontiguousarray(uvs, dtype=np.float32)
        warm_ao_rgba = np.stack([
            np.clip((0.92 * (1.0 - ao) + ao) * 255.0, 0, 255),
            np.clip((0.78 * (1.0 - ao) + ao) * 255.0, 0, 255),
            np.clip((0.84 * (1.0 - ao) + ao) * 255.0, 0, 255),
            np.full_like(ao, 255.0),
        ], axis=-1).astype(np.uint8)
        colors = np.ascontiguousarray(warm_ao_rgba, dtype=np.uint8)
        indices = np.ascontiguousarray(faces.reshape(-1), dtype=np.uint16)

        # Indices (uint16 = 5123)
        b_ind = pad4(indices.tobytes())
        bv_ind = len(buffer_views)
        buffer_views.append({"buffer": 0, "byteOffset": cur_offset, "byteLength": len(indices) * 2, "target": 34963})
        cur_offset += len(b_ind)
        bin_chunks.append(b_ind)
        acc_ind = len(accessors)
        accessors.append({"bufferView": bv_ind, "componentType": 5123, "count": int(len(indices)), "type": "SCALAR"})

        # Positions
        b_v = pad4(verts.tobytes())
        bv_v = len(buffer_views)
        buffer_views.append({"buffer": 0, "byteOffset": cur_offset, "byteLength": len(verts) * 12, "target": 34962})
        cur_offset += len(b_v)
        bin_chunks.append(b_v)
        acc_v = len(accessors)
        accessors.append({
            "bufferView": bv_v, "componentType": 5126, "count": int(len(verts)), "type": "VEC3",
            "min": verts.min(axis=0).tolist(), "max": verts.max(axis=0).tolist()
        })

        # Normals
        b_n = pad4(normals.tobytes())
        bv_n = len(buffer_views)
        buffer_views.append({"buffer": 0, "byteOffset": cur_offset, "byteLength": len(normals) * 12, "target": 34962})
        cur_offset += len(b_n)
        bin_chunks.append(b_n)
        acc_n = len(accessors)
        accessors.append({"bufferView": bv_n, "componentType": 5126, "count": int(len(normals)), "type": "VEC3"})

        # UVs
        b_uv = pad4(uvs.tobytes())
        bv_uv = len(buffer_views)
        buffer_views.append({"buffer": 0, "byteOffset": cur_offset, "byteLength": len(uvs) * 8, "target": 34962})
        cur_offset += len(b_uv)
        bin_chunks.append(b_uv)
        acc_uv = len(accessors)
        accessors.append({"bufferView": bv_uv, "componentType": 5126, "count": int(len(uvs)), "type": "VEC2"})

        # Vertex Colors (AO - normalized uint8 VEC4)
        b_col = pad4(colors.tobytes())
        bv_col = len(buffer_views)
        buffer_views.append({"buffer": 0, "byteOffset": cur_offset, "byteLength": len(colors) * 4, "target": 34962})
        cur_offset += len(b_col)
        bin_chunks.append(b_col)
        acc_col = len(accessors)
        accessors.append({"bufferView": bv_col, "componentType": 5121, "normalized": True, "count": int(len(colors)), "type": "VEC4"})

        gltf_meshes.append({
            "name": f"{n_name}_Mesh",
            "primitives": [{
                "attributes": {"POSITION": acc_v, "NORMAL": acc_n, "TEXCOORD_0": acc_uv, "COLOR_0": acc_col},
                "indices": acc_ind,
                "material": 0
            }]
        })
        gltf_nodes.append({
            "name": n_name,
            "translation": trans,
            "mesh": idx
        })

    # Texture Image
    img_buf = io.BytesIO()
    pil_img.save(img_buf, format='PNG', optimize=True)
    img_bytes = img_buf.getvalue()
    b_img = pad4(img_bytes)
    bv_img = len(buffer_views)
    buffer_views.append({"buffer": 0, "byteOffset": cur_offset, "byteLength": len(img_bytes)})
    cur_offset += len(b_img)
    bin_chunks.append(b_img)

    bin_blob = b''.join(bin_chunks)
    gltf = {
        "asset": {"version": "2.0", "generator": "StarContract-HD3D-V10-Articulated"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": gltf_nodes,
        "meshes": gltf_meshes,
        "materials": [{"name": "PlushMat", "pbrMetallicRoughness": {"baseColorTexture": {"index": 0}, "metallicFactor": 0.02, "roughnessFactor": 0.46}}],
        "textures": [{"sampler": 0, "source": 0}],
        "images": [{"bufferView": bv_img, "mimeType": "image/png"}],
        "samplers": [{"magFilter": 9729, "minFilter": 9987, "wrapS": 33071, "wrapT": 33071}],
        "accessors": accessors,
        "bufferViews": buffer_views,
        "buffers": [{"byteLength": len(bin_blob)}]
    }

    json_bytes = pad4(json.dumps(gltf, separators=(',', ':')).encode('utf-8'), b' ')
    total_len = 12 + 8 + len(json_bytes) + 8 + len(bin_blob)
    glb_bytes = (
        struct.pack('<III', 0x46546C67, 2, total_len) +
        struct.pack('<II', len(json_bytes), 0x4E4F534A) +
        json_bytes +
        struct.pack('<II', len(bin_blob), 0x004E4942) +
        bin_blob
    )
    with open(out_path, 'wb') as f:
        f.write(glb_bytes)
    return glb_bytes


def render_per_pixel_preview(nodes_list, pil_img, yaw_deg=12.0, pitch_deg=5.0, img_w=420, img_h=420):
    transformed = [transform_mesh(m, translate=t) for (_, t, m) in nodes_list]
    mesh = merge_meshes(transformed)
    verts, normals, uvs, ao, faces = mesh

    yaw = math.radians(yaw_deg)
    pitch = math.radians(pitch_deg)
    cy, sy = math.cos(yaw), math.sin(yaw)
    cp, sp = math.cos(pitch), math.sin(pitch)
    R = np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]], dtype=np.float32) @ np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]], dtype=np.float32)

    v_rot = (verts - np.array([0.0, 0.25, 0.0], dtype=np.float32)) @ R.T
    n_rot = normals @ R.T

    scale = img_w * 0.38
    cx_p, cy_p = img_w * 0.5, img_h * 0.55
    sx = cx_p + v_rot[:, 0] * scale
    sy = cy_p - v_rot[:, 1] * scale
    sz = v_rot[:, 2]

    light_dir = np.array([0.32, 0.48, 0.81], dtype=np.float32)
    light_dir /= np.linalg.norm(light_dir)
    ndotl = np.sum(n_rot * light_dir, axis=1)
    hl = np.clip(ndotl * 0.5 + 0.5, 0.0, 1.0)
    v_shade = ((0.68 + 0.34 * (hl ** 0.95)) * ao).astype(np.float32)

    half_vec = light_dir + np.array([0.0, 0.0, 1.0], dtype=np.float32)
    half_vec /= np.linalg.norm(half_vec)
    ndoth = np.clip(np.sum(n_rot * half_vec, axis=1), 0.0, 1.0)
    v_spec = ((ndoth ** 20.0) * 0.10).astype(np.float32)

    tex_arr = np.array(pil_img, dtype=np.float32) / 255.0
    th, tw, _ = tex_arr.shape

    zbuf = np.full((img_h, img_w), -1e9, dtype=np.float32)
    fbuf = np.zeros((img_h, img_w, 3), dtype=np.float32)
    fbuf[:, :] = np.array([13 / 255.0, 19 / 255.0, 36 / 255.0], dtype=np.float32)

    i0, i1, i2 = faces[:, 0], faces[:, 1], faces[:, 2]
    x0, y0, z0 = sx[i0], sy[i0], sz[i0]
    x1, y1, z1 = sx[i1], sy[i1], sz[i1]
    x2, y2, z2 = sx[i2], sy[i2], sz[i2]

    area = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
    vis = np.where(area < -1e-4)[0]

    warm_shadow_tint = np.array([0.90, 0.73, 0.80], dtype=np.float32)

    for f_idx in vis:
        ax, ay, az = x0[f_idx], y0[f_idx], z0[f_idx]
        bx, by, bz = x1[f_idx], y1[f_idx], z1[f_idx]
        cx, cy_v, cz = x2[f_idx], y2[f_idx], z2[f_idx]

        xmin = max(0, int(math.floor(min(ax, bx, cx))))
        xmax = min(img_w - 1, int(math.ceil(max(ax, bx, cx))))
        ymin = max(0, int(math.floor(min(ay, by, cy_v))))
        ymax = min(img_h - 1, int(math.ceil(max(ay, by, cy_v))))
        if xmin > xmax or ymin > ymax:
            continue

        denom = area[f_idx]
        px = np.arange(xmin, xmax + 1, dtype=np.float32)[None, :] + 0.5
        py = np.arange(ymin, ymax + 1, dtype=np.float32)[:, None] + 0.5

        w0 = ((bx - px) * (cy_v - py) - (cx - px) * (by - py)) / denom
        w1 = ((cx - px) * (ay - py) - (ax - px) * (cy_v - py)) / denom
        w2 = 1.0 - w0 - w1

        mask = (w0 >= -1e-4) & (w1 >= -1e-4) & (w2 >= -1e-4)
        if not np.any(mask):
            continue

        z_pix = w0 * az + w1 * bz + w2 * cz
        cur_z = zbuf[ymin:ymax + 1, xmin:xmax + 1]
        pass_mask = mask & (z_pix > cur_z)
        if not np.any(pass_mask):
            continue

        cur_z[pass_mask] = z_pix[pass_mask]

        vi0, vi1, vi2 = i0[f_idx], i1[f_idx], i2[f_idx]
        u_pix = w0[pass_mask] * uvs[vi0, 0] + w1[pass_mask] * uvs[vi1, 0] + w2[pass_mask] * uvs[vi2, 0]
        v_pix = w0[pass_mask] * uvs[vi0, 1] + w1[pass_mask] * uvs[vi1, 1] + w2[pass_mask] * uvs[vi2, 1]
        sh_pix = w0[pass_mask] * v_shade[vi0] + w1[pass_mask] * v_shade[vi1] + w2[pass_mask] * v_shade[vi2]
        sp_pix = w0[pass_mask] * v_spec[vi0] + w1[pass_mask] * v_spec[vi1] + w2[pass_mask] * v_spec[vi2]

        tx = np.clip((u_pix * (tw - 1)).astype(np.int32), 0, tw - 1)
        ty = np.clip((v_pix * (th - 1)).astype(np.int32), 0, th - 1)
        t_col = tex_arr[ty, tx]

        s_factor = np.clip((sh_pix - 0.55) / 0.47, 0.0, 1.0)
        shade_rgb = warm_shadow_tint[None, :] * (1.0 - s_factor[:, None]) + np.ones((1, 3), dtype=np.float32) * (s_factor[:, None] * 1.03)
        lit = np.clip(t_col * shade_rgb + sp_pix[:, None], 0.0, 1.0)
        sub_fbuf = fbuf[ymin:ymax + 1, xmin:xmax + 1]
        sub_fbuf[pass_mask] = lit

    return Image.fromarray((fbuf * 255).astype(np.uint8))


if __name__ == '__main__':
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    models_dir = os.path.join(base_dir, 'src', 'models')
    tools_dir = os.path.join(base_dir, 'tools')
    os.makedirs(models_dir, exist_ok=True)
    os.makedirs(tools_dir, exist_ok=True)

    # Remove legacy monolithic 39.6MB bundle if present
    old_bundle = os.path.join(models_dir, 'models_bundle.js')
    if os.path.exists(old_bundle):
        os.remove(old_bundle)

    species_list = ['cat', 'dog', 'tiger', 'bunny']
    grid_img = Image.new('RGB', (420 * 4, 420 * 2), (10, 15, 29))

    for s_idx, sp in enumerate(species_list):
        for st in [1, 2, 3, 4]:
            key = f"{sp}_stage{st}"
            print(f"Sculpting & Exporting Optimized V10.1 .glb: {key}...")
            nodes_list = build_articulated_nodes(sp, st)
            tex = generate_studio_texture(sp, st, size=1024)
            glb_path = os.path.join(models_dir, f"{key}.glb")
            glb_bytes = export_articulated_glb(nodes_list, tex, glb_path)

            # Write per-model lazy-loadable JS wrapper for file:// zero-CORS support
            b64_str = base64.b64encode(glb_bytes).decode('ascii')
            js_path = os.path.join(models_dir, f"{key}.glb.js")
            with open(js_path, 'w', encoding='utf-8') as jf:
                jf.write("window.STAR_CONTRACT_GLB_MODELS=window.STAR_CONTRACT_GLB_MODELS||{};")
                jf.write(f'window.STAR_CONTRACT_GLB_MODELS["{key}"]="{b64_str}";\n')

            if st in (1, 4):
                row = 0 if st == 1 else 1
                prev = render_per_pixel_preview(nodes_list, tex, yaw_deg=12.0, pitch_deg=5.0)
                grid_img.paste(prev, (s_idx * 420, row * 420))

    preview_path = os.path.join(tools_dir, 'preview_grid_v10.png')
    grid_img.save(preview_path)
    print("Saved optimized preview grid & per-model .glb/.glb.js bundles to:", models_dir)
