#!/usr/bin/env python3
"""Publish the current 31-column E290 gateway/sniffer CSV stream to ROS1."""
from __future__ import print_function

import csv

import rospy
import serial
from esp_nodes.msg import SensorNodeData

NUM_COLUMNS = 31


def to_float(text):
    text = text.strip()
    return float(text) if text else 0.0


def to_int(text):
    text = text.strip()
    return int(text) if text else 0


def parse_line(line, msg):
    """Fill a SensorNodeData message from one exact current-schema CSV row."""
    row = next(csv.reader([line]))
    if len(row) != NUM_COLUMNS:
        return False

    try:
        msg.node_id = to_int(row[1])
        msg.node_kind = to_int(row[2])
        msg.sequence = to_int(row[3])
        msg.via_node = to_int(row[4])
        msg.rssi_dbm = to_float(row[5])
        msg.snr_db = to_float(row[6])
        msg.hops = to_int(row[7])
        msg.valid_mask = to_int(row[8])
        msg.report_interval_ms = to_int(row[9])
        msg.sample_uptime_ms = to_int(row[10])
        msg.acceleration_g = [to_float(v) for v in row[11:14]]
        msg.velocity_mm_s = [to_float(v) for v in row[14:17]]
        msg.displacement_um = [to_float(v) for v in row[17:20]]
        msg.frequency_hz = [to_float(v) for v in row[20:23]]
        msg.sensor_temp_c = to_float(row[23])
        msg.distance_mm = to_float(row[24])
        msg.roll_deg = to_float(row[25])
        msg.pitch_deg = to_float(row[26])
        msg.yaw_deg = to_float(row[27])
        msg.ambient_temp_c = to_float(row[28])
        msg.relative_humidity_pct = to_float(row[29])
        msg.leak_raw = to_float(row[30])
    except (TypeError, ValueError):
        return False
    return True


def main():
    rospy.init_node("esp_serial_bridge", anonymous=True)
    port = rospy.get_param("~port", "/dev/ttyACM0")
    baud = rospy.get_param("~baud", 115200)
    pub = rospy.Publisher("/esp_nodes/data", SensorNodeData, queue_size=50)
    rospy.loginfo("Bridge ready: %s @ %d -> /esp_nodes/data", port, baud)

    while not rospy.is_shutdown():
        try:
            with serial.Serial(port, baud, timeout=1) as ser:
                rospy.loginfo("Serial port %s opened", port)
                while not rospy.is_shutdown():
                    raw = ser.readline()
                    if not raw:
                        continue
                    line = raw.decode("utf-8", errors="replace").strip()
                    if not line or not line[0].isdigit():
                        continue
                    msg = SensorNodeData()
                    msg.header.stamp = rospy.Time.now()
                    if parse_line(line, msg):
                        pub.publish(msg)
        except serial.SerialException as exc:
            rospy.logwarn_throttle(5, "Serial error: %s; retrying in 2 s", exc)
            rospy.sleep(2)


if __name__ == "__main__":
    main()
