"""Exercise existing perception clients on one saved observation, not a trial."""
import argparse
import json
from pathlib import Path
import sys
import time

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from robolab.services.contracts import ServiceHandle
from robolab.services.clients.sam3 import Sam3Client
from robolab.services.clients.molmo import MolmoClient
from robolab.services.clients.contact_graspnet import ContactGraspNetClient


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--observation', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    if args.output.exists():
        raise RuntimeError('Refusing to overwrite probe result')
    image = Image.open(args.observation / 'rgb.png').convert('RGB')
    depth = np.load(args.observation / 'depth.npy', allow_pickle=False)
    if depth.ndim == 3 and depth.shape[-1] == 1:
        depth = depth[..., 0]
    intrinsic = np.load(args.observation / 'intrinsics.npy', allow_pickle=False)
    if depth.shape != (image.height, image.width) or intrinsic.shape != (3, 3):
        raise ValueError('Saved observation does not satisfy 2D depth/3x3 intrinsics contract')
    report = {'scope': 'real node1-to-node4 perception inference, not benchmark scoring', 'services': {}}
    started = time.monotonic()
    masks = Sam3Client(ServiceHandle('sam3', 'http://127.0.0.1:18114', 30, '1', 'sam3-default')).segment_text(image, 'banana')
    report['services']['sam3'] = {'seconds': time.monotonic() - started, 'masks': len(masks)}
    print(json.dumps(report['services']), flush=True)
    started = time.monotonic()
    points = MolmoClient(ServiceHandle('molmo', 'http://127.0.0.1:18122/v1', 120, '1', 'allenai/Molmo2-8B')).point(image, ['banana'])
    report['services']['molmo'] = {'seconds': time.monotonic() - started, 'points': points}
    if not masks:
        raise RuntimeError('No segmentation for GraspNet diagnostic')
    mask = max(masks, key=lambda row: row['score'])['mask'].astype(np.int32)
    if mask.shape != depth.shape:
        raise ValueError('Segmentation/depth dimensions differ')
    started = time.monotonic()
    grasps, scores, contacts = ContactGraspNetClient(ServiceHandle('contact_graspnet', 'http://127.0.0.1:18115', 120, '1', 'contact-graspnet-pytorch')).plan(depth, intrinsic, mask, 1)
    report['services']['graspnet'] = {'seconds': time.monotonic() - started,
        'grasps_shape': list(grasps.shape), 'scores_shape': list(scores.shape), 'contacts_shape': list(contacts.shape)}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2))
    print(json.dumps(report), flush=True)


if __name__ == '__main__':
    main()
