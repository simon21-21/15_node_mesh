# One current-protocol data packet heard by E290 sniffer node 16.
std_msgs/Header header

uint8 node_id
uint8 node_kind
uint16 sequence
uint8 via_node
float32 rssi_dbm
float32 snr_db
uint8 hops
uint8 valid_mask
uint16 report_interval_ms
uint32 sample_uptime_ms

float32[3] acceleration_g
float32[3] velocity_mm_s
float32[3] displacement_um
float32[3] frequency_hz

float32 sensor_temp_c
float32 distance_mm
float32 roll_deg
float32 pitch_deg
float32 yaw_deg
float32 ambient_temp_c
float32 relative_humidity_pct
float32 leak_raw
