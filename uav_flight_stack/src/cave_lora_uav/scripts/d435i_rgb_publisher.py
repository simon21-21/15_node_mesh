#!/usr/bin/env python3
"""Lightweight single-owner D435i RGB ROS publisher (/camera/color/image_raw/compressed).

Uses auto-detected D435i V4L2 RGB node (via tpsegformer/find_d435i_rgb.py) to avoid
librealsense2_camera OpenCV ABI issues and unnecessary depth USB bandwidth.
Auto-reconnects on transient USB hiccups.
"""
import argparse
import subprocess
import sys
import time

import cv2
import rospy
from sensor_msgs.msg import CompressedImage


def find_d435i_device(finder_path: str) -> str:
    try:
        out = subprocess.check_output([sys.executable, finder_path], text=True, timeout=5).strip()
        if out:
            return out
    except Exception as exc:
        rospy.logwarn("[d435i_rgb] find_d435i_rgb.py failed: %s", exc)
    return "/dev/video6"


def open_camera(device: str, width: int, height: int, fps: int):
    cap = cv2.VideoCapture(device, cv2.CAP_V4L2)
    if not cap.isOpened():
        return None
    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"YUYV"))
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
    cap.set(cv2.CAP_PROP_FPS, fps)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    cap.set(cv2.CAP_PROP_BACKLIGHT, 1)
    try:
        subprocess.run(
            ["v4l2-ctl", "-d", device, "--set-ctrl=backlight_compensation=1"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=2, check=False,
        )
    except Exception:
        pass
    return cap


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--device", default="auto", help="V4L2 device path or 'auto'")
    ap.add_argument("--finder", default="/home/nvidia/28com_uav_riskmap/tpsegformer/find_d435i_rgb.py")
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--height", type=int, default=720)
    ap.add_argument("--fps", type=int, default=15)
    ap.add_argument("--jpeg-quality", type=int, default=90)
    ap.add_argument("--topic", default="/camera/color/image_raw/compressed")
    args = ap.parse_args(rospy.myargv()[1:])

    rospy.init_node("d435i_rgb_publisher", anonymous=False)
    pub = rospy.Publisher(args.topic, CompressedImage, queue_size=2)
    encode_params = [int(cv2.IMWRITE_JPEG_QUALITY), int(args.jpeg_quality)]
    min_period = 1.0 / max(1.0, float(args.fps))

    cap = None
    last_pub = 0.0
    frames = 0
    try:
        while not rospy.is_shutdown():
            if cap is None:
                dev = find_d435i_device(args.finder) if args.device == "auto" else args.device
                rospy.loginfo("[d435i_rgb] Opening D435i RGB on %s (%dx%d@%dfps)...", dev, args.width, args.height, args.fps)
                cap = open_camera(dev, args.width, args.height, args.fps)
                if cap is None:
                    rospy.logwarn("[d435i_rgb] Failed to open %s; retrying in 1.5s", dev)
                    time.sleep(1.5)
                    continue
                rospy.loginfo("[d435i_rgb] Opened %s successfully -> publishing %s", dev, args.topic)

            ok, frame = cap.read()
            if not ok or frame is None:
                rospy.logwarn("[d435i_rgb] Frame read failed; reconnecting camera...")
                cap.release()
                cap = None
                time.sleep(1.0)
                continue

            now = time.monotonic()
            if now - last_pub < min_period:
                continue
            last_pub = now

            ok_enc, buf = cv2.imencode(".jpg", frame, encode_params)
            if not ok_enc:
                continue
            msg = CompressedImage()
            msg.header.stamp = rospy.Time.now()
            msg.header.frame_id = "camera_color_optical_frame"
            msg.format = "jpeg"
            msg.data = buf.tobytes()
            pub.publish(msg)
            frames += 1
            if frames == 1 or frames % 150 == 0:
                rospy.loginfo("[d435i_rgb] Published %d frames (%dx%d, %d bytes)", frames, frame.shape[1], frame.shape[0], len(msg.data))
    finally:
        if cap is not None:
            cap.release()
    return 0


if __name__ == "__main__":
    sys.exit(main())
