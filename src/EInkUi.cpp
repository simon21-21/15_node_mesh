#include "EInkUi.h"
#include <SPI.h>
#include <cstring>
#include <GxEPD2_BW.h>
#include <Fonts/FreeMonoBold9pt7b.h>
#include <Fonts/FreeMono9pt7b.h>
#include "AppConfig.h"
#include "BoardPins.h"

static SPIClass gEinkSpi(HSPI);
static GxEPD2_BW<GxEPD2_290_T94_V2, GxEPD2_290_T94_V2::HEIGHT> gDisplay(
    GxEPD2_290_T94_V2(Pins::EINK_CS, Pins::EINK_DC, Pins::EINK_RST, Pins::EINK_BUSY));

namespace {

bool errorIsOk(const char* error) {
  return error && strcmp(error, "OK") == 0;
}

// Compact codes are used because the E290 display is only 296 pixels wide.
// The full Modbus error text remains available from ModbusRtuMaster::lastError().
const char* compactRs485Code(const char* error) {
  if (!error || error[0] == '\0' || strcmp(error, "--") == 0 ||
      strcmp(error, "not sampled") == 0) {
    return "--";
  }
  if (strcmp(error, "OK") == 0) return "OK";
  if (strstr(error, "timeout") || strstr(error, "short")) return "TO";
  if (strstr(error, "CRC")) return "CRC";
  if (strstr(error, "slave") || strstr(error, "address")) return "ADR";
  if (strstr(error, "function")) return "FC";
  if (strstr(error, "byte count")) return "LEN";
  if (strstr(error, "exception")) return "EXC";
  return "ER";
}

}  // namespace

bool EInkUi::begin() {
  pinMode(Pins::EINK_POWER, OUTPUT);
  digitalWrite(Pins::EINK_POWER, HIGH);
  delay(20);
  gEinkSpi.begin(Pins::EINK_SCK, -1, Pins::EINK_MOSI, Pins::EINK_CS);
  gDisplay.epd2.selectSPI(gEinkSpi, SPISettings(4000000, MSBFIRST, SPI_MODE0));
  gDisplay.init(115200, true, 2, false);
  gDisplay.setRotation(1);
  gDisplay.setTextColor(GxEPD_BLACK);
  return true;
}

void EInkUi::showNode(uint8_t nodeId, Protocol::NodeKind kind,
                      const Protocol::SensorPayload& d, uint16_t sequence,
                      bool radioOk, bool routeOk, uint8_t parentId,
                      uint8_t routeHops, const char* vibrationError,
                      const char* auxiliaryError, const char* thirdError) {
  const bool vibrationOk = errorIsOk(vibrationError);
  const bool auxiliaryOk = errorIsOk(auxiliaryError);
  const bool hasThirdSensor = kind == Protocol::NodeKind::Environment ||
                              kind == Protocol::NodeKind::Water;
  const bool thirdOk = !hasThirdSensor || errorIsOk(thirdError);
  const bool busOk = vibrationOk && auxiliaryOk && thirdOk;
  const char* vibCode = compactRs485Code(vibrationError);
  const char* auxCode = compactRs485Code(auxiliaryError);
  const char* thirdCode = compactRs485Code(thirdError);

  const char* title = "VIB+HWT901B";
  if (kind == Protocol::NodeKind::Distance) title = "VIB+DIST";
  else if (kind == Protocol::NodeKind::Environment) title = "VIB+T/H+LEAK";
  else if (kind == Protocol::NodeKind::TempHum) title = "VIB+T/H";
  else if (kind == Protocol::NodeKind::Water) title = "VIB+DIST+LEAK";

  gDisplay.setFullWindow();
  gDisplay.firstPage();
  do {
    gDisplay.fillScreen(GxEPD_WHITE);
    gDisplay.setFont(&FreeMonoBold9pt7b);
    gDisplay.setCursor(4, 16);
    gDisplay.printf("N%u %s", nodeId, title);

    gDisplay.setFont(&FreeMono9pt7b);
    gDisplay.setCursor(4, 36);
    gDisplay.printf("Seq:%u L:%s RS:%s", sequence, radioOk ? "OK" : "ER",
                    busOk ? "OK" : "ER");

    gDisplay.setCursor(4, 56);
    if (routeOk) gDisplay.printf("Route P:%u H:%u", parentId, routeHops);
    else gDisplay.print("Route: DIRECT/WAIT");

    gDisplay.setCursor(4, 76);
    if (d.validMask & Protocol::VALID_VIBRATION) {
      // 600.00 x 3 plus unit must fit the 296 px panel: use the compact font.
      gDisplay.setFont(nullptr);
      gDisplay.setTextSize(1);
      gDisplay.printf("Vel: %.2f %.2f %.2f mm/s", d.velocityMmS[0],
                      d.velocityMmS[1], d.velocityMmS[2]);
      gDisplay.setFont(&FreeMono9pt7b);
    } else {
      gDisplay.print("Vel: -- -- -- mm/s");
    }

    gDisplay.setCursor(4, 96);
    if (kind == Protocol::NodeKind::Distance || kind == Protocol::NodeKind::Water) {
      if (d.validMask & Protocol::VALID_DISTANCE) {
        gDisplay.printf("Distance: %.3f m", d.distanceMm / 1000.0f);
      } else {
        gDisplay.print("Distance: ---.--- m");
      }
    } else if (kind == Protocol::NodeKind::Inclinometer) {
      if (d.validMask & Protocol::VALID_INCLINATION) {
        gDisplay.printf("R/P/Y:%.1f %.1f %.1f", d.rollDeg, d.pitchDeg, d.yawDeg);
      } else {
        gDisplay.print("R/P/Y: --.- --.- --.-");
      }
    } else {
      const bool thOk = (d.validMask & Protocol::VALID_ENV_TEMPERATURE) &&
                        (d.validMask & Protocol::VALID_ENV_HUMIDITY);
      if (thOk) gDisplay.printf("T:%.1fC H:%.1f%%", d.rollDeg, d.pitchDeg);
      else gDisplay.print("T:--.-C H:--.-%");
    }

    gDisplay.setCursor(4, 116);
    if (kind == Protocol::NodeKind::Distance) {
      gDisplay.printf("RS V:%s D:%s", vibCode, auxCode);
    } else if (kind == Protocol::NodeKind::Inclinometer) {
      gDisplay.printf("RS V:%s T:%s", vibCode, auxCode);
    } else if (kind == Protocol::NodeKind::TempHum) {
      gDisplay.printf("RS V:%s T:%s", vibCode, auxCode);
    } else if (kind == Protocol::NodeKind::Water) {
      if (d.validMask & Protocol::VALID_WATER_LEAK) {
        gDisplay.printf("Leak:%u V:%s D:%s W:%s", static_cast<unsigned>(d.yawDeg + 0.5f),
                        vibCode, auxCode, thirdCode);
      } else {
        gDisplay.printf("Leak:- V:%s D:%s W:%s", vibCode, auxCode, thirdCode);
      }
    } else {
      if (d.validMask & Protocol::VALID_WATER_LEAK) {
        gDisplay.printf("Leak:%u V:%s T:%s W:%s", static_cast<unsigned>(d.yawDeg + 0.5f),
                        vibCode, auxCode, thirdCode);
      } else {
        gDisplay.printf("Leak:- V:%s T:%s W:%s", vibCode, auxCode, thirdCode);
      }
    }
  } while (gDisplay.nextPage());
}

void EInkUi::showGateway(uint32_t packetCount, uint8_t activeNodes,
                         uint8_t lastNode, uint16_t lastSequence,
                         float rssi, float snr, uint8_t hops, bool radioOk) {
  gDisplay.setFullWindow();
  gDisplay.firstPage();
  do {
    gDisplay.fillScreen(GxEPD_WHITE);
    gDisplay.setFont(&FreeMonoBold9pt7b);
    gDisplay.setCursor(4, 18);
    gDisplay.print("LORA TREE GATEWAY");
    gDisplay.setFont(&FreeMono9pt7b);
    gDisplay.setCursor(4, 42);
    gDisplay.printf("Radio:%s Active:%u/%u", radioOk ? "OK" : "ER", activeNodes,
                    Config::EXPECTED_SENSOR_NODE_COUNT);
    gDisplay.setCursor(4, 64);
    gDisplay.printf("Packets: %lu", static_cast<unsigned long>(packetCount));
    gDisplay.setCursor(4, 86);
    gDisplay.printf("Last: N%u S%u H%u", lastNode, lastSequence, hops);
    gDisplay.setCursor(4, 108);
    gDisplay.printf("RSSI %.1f SNR %.1f", rssi, snr);
  } while (gDisplay.nextPage());
}

void EInkUi::showSniffer(uint8_t nodeId, uint32_t packetCount,
                         uint8_t heardNodes, uint8_t lastNode,
                         uint16_t lastSequence, uint8_t hops, float rssi,
                         float snr, bool radioOk) {
  gDisplay.setFullWindow();
  gDisplay.firstPage();
  do {
    gDisplay.fillScreen(GxEPD_WHITE);
    gDisplay.setFont(&FreeMonoBold9pt7b);
    gDisplay.setCursor(4, 18);
#if defined(SNIFFER_ROLE_UAV)
    gDisplay.printf("LORA UAV N%u", nodeId);
#else
    gDisplay.printf("LORA SNIFFER N%u", nodeId);
#endif
    gDisplay.setFont(&FreeMono9pt7b);
    gDisplay.setCursor(4, 42);
    gDisplay.printf("Radio:%s Pkts:%lu", radioOk ? "OK" : "ER",
                    static_cast<unsigned long>(packetCount));
    gDisplay.setCursor(4, 64);
    gDisplay.printf("Heard:%u/%u", heardNodes,
                    Config::EXPECTED_SENSOR_NODE_COUNT);
    gDisplay.setCursor(4, 86);
    gDisplay.printf("Last:N%u S%u H%u", lastNode, lastSequence, hops);
    gDisplay.setCursor(4, 108);
    gDisplay.printf("RSSI %.1f SNR %.1f", rssi, snr);
  } while (gDisplay.nextPage());
}
