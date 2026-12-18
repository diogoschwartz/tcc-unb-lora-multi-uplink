#ifndef SENSOR_BOARD_H
#define SENSOR_BOARD_H

#include <stdbool.h>
#include <stdint.h>

typedef struct
{
  bool scd41Present;
  bool bme680Present;
  bool lis2dw12Present;
  bool lps22hhPresent;
  bool ltr390Present;
  bool eepromPresent;
  bool scd41Valid;
  bool lps22hhValid;
  bool ltr390Valid;
  bool lis2dw12Valid;
  bool bme680Valid;
  int16_t temperatureDeciC;
  uint16_t humidityPct;
  uint16_t co2Ppm;
  uint16_t pressureDeciHPa;
  uint32_t alsRaw;
  uint32_t uvsRaw;
  int16_t accelXmg;
  int16_t accelYmg;
  int16_t accelZmg;
  uint16_t bme680GasKOhms;
  uint8_t presenceMask;
} SensorBoardReadings_t;

void SensorBoard_Init(void);
void SensorBoard_Read(SensorBoardReadings_t *readings);

#endif
