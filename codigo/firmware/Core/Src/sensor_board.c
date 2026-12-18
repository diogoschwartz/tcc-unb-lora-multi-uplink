#include "sensor_board.h"

#include "i2c.h"
#include "main.h"

#define SENSOR_RAIL_PORT GPIOA
#define SENSOR_RAIL_PIN  GPIO_PIN_1

#define SCD41_ADDR       (0x62U << 1)
#define LIS2DW12_ADDR    (0x19U << 1)
#define M24C02_ADDR      (0x50U << 1)
#define LTR390_ADDR      (0x53U << 1)
#define LPS22HH_ADDR     (0x5DU << 1)
#define BME680_ADDR      (0x76U << 1)

#define SENSOR_I2C_TIMEOUT 50U

#define SENSOR_MASK_LIS2DW12 0x01U
#define SENSOR_MASK_EEPROM   0x02U
#define SENSOR_MASK_LTR390   0x04U
#define SENSOR_MASK_LPS22HH  0x08U
#define SENSOR_MASK_SCD41    0x10U
#define SENSOR_MASK_BME680   0x20U

#define LPS22HH_WHO_AM_I_REG     0x0FU
#define LPS22HH_WHO_AM_I_VALUE   0xB3U
#define LPS22HH_CTRL_REG1        0x10U
#define LPS22HH_PRESS_OUT_XL     0x28U

#define LTR390_MAIN_CTRL         0x00U
#define LTR390_MEAS_RATE         0x04U
#define LTR390_GAIN              0x05U
#define LTR390_PART_ID           0x06U
#define LTR390_ALS_DATA          0x0DU
#define LTR390_UVS_DATA          0x10U

#define LIS2DW12_WHO_AM_I_REG    0x0FU
#define LIS2DW12_WHO_AM_I_VALUE  0x44U
#define LIS2DW12_CTRL1           0x20U
#define LIS2DW12_CTRL6           0x25U
#define LIS2DW12_OUT_X_L         0x28U

#define BME680_CHIP_ID_REG       0xD0U
#define BME680_CHIP_ID_VALUE     0x61U
#define BME680_RESET_REG         0xE0U
#define BME680_RESET_CMD         0xB6U
#define BME680_VARIANT_ID_REG    0xF0U
#define BME680_COEFF1_REG        0x8AU
#define BME680_COEFF2_REG        0xE1U
#define BME680_COEFF3_REG        0x00U
#define BME680_FIELD0_REG        0x1DU
#define BME680_CTRL_GAS_0_REG    0x70U
#define BME680_CTRL_GAS_1_REG    0x71U
#define BME680_CTRL_HUM_REG      0x72U
#define BME680_CTRL_MEAS_REG     0x74U
#define BME680_CONFIG_REG        0x75U
#define BME680_RES_HEAT0_REG     0x5AU
#define BME680_GAS_WAIT0_REG     0x64U

#define BME680_NEW_DATA_MASK     0x80U
#define BME680_GAS_VALID_MASK    0x20U
#define BME680_HEAT_STAB_MASK    0x10U
#define BME680_GAS_RANGE_MASK    0x0FU

static bool SensorBoardInitialized;
static bool Scd41Started;
static bool Lps22hhInitialized;
static bool Ltr390Initialized;
static bool Lis2dw12Initialized;
static bool Bme680Initialized;
static uint32_t Scd41StartTick;
static SensorBoardReadings_t LastReadings;

typedef struct
{
  uint16_t parH1;
  uint16_t parH2;
  int8_t parH3;
  int8_t parH4;
  int8_t parH5;
  uint8_t parH6;
  int8_t parH7;
  int8_t parGh1;
  int16_t parGh2;
  int8_t parGh3;
  uint16_t parT1;
  int16_t parT2;
  int8_t parT3;
  uint16_t parP1;
  int16_t parP2;
  int8_t parP3;
  int16_t parP4;
  int16_t parP5;
  int8_t parP6;
  int8_t parP7;
  int16_t parP8;
  int16_t parP9;
  uint8_t parP10;
  int32_t tFine;
  uint8_t resHeatRange;
  int8_t resHeatVal;
  int8_t rangeSwErr;
  uint8_t variantId;
} Bme680Calib_t;

static Bme680Calib_t Bme680Calib;

static bool I2cReady(uint16_t address);
static HAL_StatusTypeDef I2cReadReg(uint16_t address, uint8_t reg, uint8_t *data, uint16_t size);
static HAL_StatusTypeDef I2cWriteReg(uint16_t address, uint8_t reg, uint8_t value);
static void Lps22hhInit(void);
static bool Lps22hhReadPressure(SensorBoardReadings_t *readings);
static void Ltr390Init(void);
static bool Ltr390ReadLight(SensorBoardReadings_t *readings);
static void Lis2dw12Init(void);
static bool Lis2dw12ReadAccel(SensorBoardReadings_t *readings);
static void Bme680Init(void);
static bool Bme680Read(SensorBoardReadings_t *readings);
static bool Bme680ReadCalibration(void);
static int16_t Bme680CalcTemperature(uint32_t tempAdc);
static uint32_t Bme680CalcPressure(uint32_t presAdc);
static uint32_t Bme680CalcHumidity(uint16_t humAdc);
static uint32_t Bme680CalcGasResistanceLow(uint16_t gasResAdc, uint8_t gasRange);
static uint32_t Bme680CalcGasResistanceHigh(uint16_t gasResAdc, uint8_t gasRange);
static uint8_t Bme680CalcResHeat(uint16_t tempC);
static uint8_t Bme680CalcGasWait(uint16_t durationMs);
static void Scd41StartPeriodicMeasurement(void);
static void Scd41StopPeriodicMeasurement(void);
static bool Scd41DataReady(void);
static bool Scd41ReadMeasurement(SensorBoardReadings_t *readings);
static HAL_StatusTypeDef Scd41Command(uint16_t command);
static uint8_t Scd41Crc(const uint8_t *data);
static uint16_t U16Be(const uint8_t *data);

void SensorBoard_Init(void)
{
  GPIO_InitTypeDef GPIO_InitStruct = {0};

  if (SensorBoardInitialized == true)
  {
    return;
  }

  __HAL_RCC_GPIOA_CLK_ENABLE();
  HAL_GPIO_WritePin(SENSOR_RAIL_PORT, SENSOR_RAIL_PIN, GPIO_PIN_SET);

  GPIO_InitStruct.Pin = SENSOR_RAIL_PIN;
  GPIO_InitStruct.Mode = GPIO_MODE_OUTPUT_PP;
  GPIO_InitStruct.Pull = GPIO_NOPULL;
  GPIO_InitStruct.Speed = GPIO_SPEED_FREQ_LOW;
  HAL_GPIO_Init(SENSOR_RAIL_PORT, &GPIO_InitStruct);

  HAL_Delay(20U);
  MX_I2C1_Init();
  HAL_Delay(5U);

  LastReadings.temperatureDeciC = 0;
  LastReadings.humidityPct = 0U;
  LastReadings.co2Ppm = 0U;
  LastReadings.pressureDeciHPa = 0U;
  LastReadings.alsRaw = 0UL;
  LastReadings.uvsRaw = 0UL;
  LastReadings.accelXmg = 0;
  LastReadings.accelYmg = 0;
  LastReadings.accelZmg = 0;
  LastReadings.bme680GasKOhms = 0U;

  if (I2cReady(SCD41_ADDR) == true)
  {
    Scd41StopPeriodicMeasurement();
  }
  Scd41StartPeriodicMeasurement();
  SensorBoardInitialized = true;
}

void SensorBoard_Read(SensorBoardReadings_t *readings)
{
  if (readings == NULL)
  {
    return;
  }

  SensorBoard_Init();

  LastReadings.lis2dw12Present = I2cReady(LIS2DW12_ADDR);
  LastReadings.eepromPresent = I2cReady(M24C02_ADDR);
  LastReadings.ltr390Present = I2cReady(LTR390_ADDR);
  LastReadings.lps22hhPresent = I2cReady(LPS22HH_ADDR);
  LastReadings.scd41Present = I2cReady(SCD41_ADDR);
  LastReadings.bme680Present = I2cReady(BME680_ADDR);
  LastReadings.lps22hhValid = false;
  LastReadings.ltr390Valid = false;
  LastReadings.lis2dw12Valid = false;
  LastReadings.bme680Valid = false;
  LastReadings.presenceMask = 0U;
  LastReadings.presenceMask |= LastReadings.lis2dw12Present ? SENSOR_MASK_LIS2DW12 : 0U;
  LastReadings.presenceMask |= LastReadings.eepromPresent ? SENSOR_MASK_EEPROM : 0U;
  LastReadings.presenceMask |= LastReadings.ltr390Present ? SENSOR_MASK_LTR390 : 0U;
  LastReadings.presenceMask |= LastReadings.lps22hhPresent ? SENSOR_MASK_LPS22HH : 0U;
  LastReadings.presenceMask |= LastReadings.scd41Present ? SENSOR_MASK_SCD41 : 0U;
  LastReadings.presenceMask |= LastReadings.bme680Present ? SENSOR_MASK_BME680 : 0U;

  if ((LastReadings.scd41Present == true) && (Scd41Started == false))
  {
    Scd41StartPeriodicMeasurement();
  }
  if (LastReadings.lps22hhPresent == true)
  {
    if (Lps22hhInitialized == false)
    {
      Lps22hhInit();
    }
    LastReadings.lps22hhValid = Lps22hhReadPressure(&LastReadings);
  }
  if (LastReadings.ltr390Present == true)
  {
    if (Ltr390Initialized == false)
    {
      Ltr390Init();
    }
    LastReadings.ltr390Valid = Ltr390ReadLight(&LastReadings);
  }
  if (LastReadings.lis2dw12Present == true)
  {
    if (Lis2dw12Initialized == false)
    {
      Lis2dw12Init();
    }
    LastReadings.lis2dw12Valid = Lis2dw12ReadAccel(&LastReadings);
  }
  if (LastReadings.bme680Present == true)
  {
    if (Bme680Initialized == false)
    {
      Bme680Init();
    }
    LastReadings.bme680Valid = Bme680Read(&LastReadings);
  }

  if ((Scd41Started == true) &&
      ((HAL_GetTick() - Scd41StartTick) >= 5000U) &&
      (Scd41DataReady() == true))
  {
    if (Scd41ReadMeasurement(&LastReadings) == true)
    {
      LastReadings.scd41Valid = true;
    }
  }

  *readings = LastReadings;
}

static bool I2cReady(uint16_t address)
{
  return (HAL_I2C_IsDeviceReady(&hi2c1, address, 1U, SENSOR_I2C_TIMEOUT) == HAL_OK);
}

static HAL_StatusTypeDef I2cReadReg(uint16_t address, uint8_t reg, uint8_t *data, uint16_t size)
{
  return HAL_I2C_Mem_Read(&hi2c1, address, reg, I2C_MEMADD_SIZE_8BIT, data, size, SENSOR_I2C_TIMEOUT);
}

static HAL_StatusTypeDef I2cWriteReg(uint16_t address, uint8_t reg, uint8_t value)
{
  return HAL_I2C_Mem_Write(&hi2c1, address, reg, I2C_MEMADD_SIZE_8BIT, &value, 1U, SENSOR_I2C_TIMEOUT);
}

static void Lps22hhInit(void)
{
  uint8_t whoAmI = 0U;

  if (I2cReadReg(LPS22HH_ADDR, LPS22HH_WHO_AM_I_REG, &whoAmI, 1U) != HAL_OK)
  {
    return;
  }
  if (whoAmI != LPS22HH_WHO_AM_I_VALUE)
  {
    return;
  }

  if (I2cWriteReg(LPS22HH_ADDR, LPS22HH_CTRL_REG1, 0x12U) == HAL_OK)
  {
    Lps22hhInitialized = true;
  }
}

static bool Lps22hhReadPressure(SensorBoardReadings_t *readings)
{
  uint8_t data[3];
  int32_t rawPressure;

  if (Lps22hhInitialized == false)
  {
    return false;
  }

  if (I2cReadReg(LPS22HH_ADDR, LPS22HH_PRESS_OUT_XL, data, sizeof(data)) != HAL_OK)
  {
    return false;
  }

  rawPressure = ((int32_t)data[2] << 16) | ((int32_t)data[1] << 8) | data[0];
  if ((rawPressure & 0x00800000L) != 0L)
  {
    rawPressure |= 0xFF000000L;
  }
  if (rawPressure < 0)
  {
    return false;
  }

  readings->pressureDeciHPa = (uint16_t)(((uint32_t)rawPressure * 10UL) / 4096UL);
  return true;
}

static void Ltr390Init(void)
{
  uint8_t partId = 0U;

  if (I2cReadReg(LTR390_ADDR, LTR390_PART_ID, &partId, 1U) != HAL_OK)
  {
    return;
  }
  if ((partId >> 4) != 0x0BU)
  {
    return;
  }

  if ((I2cWriteReg(LTR390_ADDR, LTR390_MEAS_RATE, 0x22U) == HAL_OK) &&
      (I2cWriteReg(LTR390_ADDR, LTR390_GAIN, 0x01U) == HAL_OK))
  {
    Ltr390Initialized = true;
  }
}

static bool Ltr390ReadLight(SensorBoardReadings_t *readings)
{
  uint8_t data[3];

  if (Ltr390Initialized == false)
  {
    return false;
  }

  if (I2cWriteReg(LTR390_ADDR, LTR390_MAIN_CTRL, 0x02U) != HAL_OK)
  {
    return false;
  }
  HAL_Delay(120U);
  if (I2cReadReg(LTR390_ADDR, LTR390_ALS_DATA, data, sizeof(data)) != HAL_OK)
  {
    return false;
  }
  readings->alsRaw = ((uint32_t)data[2] << 16) | ((uint32_t)data[1] << 8) | data[0];

  if (I2cWriteReg(LTR390_ADDR, LTR390_MAIN_CTRL, 0x0AU) != HAL_OK)
  {
    return false;
  }
  HAL_Delay(120U);
  if (I2cReadReg(LTR390_ADDR, LTR390_UVS_DATA, data, sizeof(data)) != HAL_OK)
  {
    return false;
  }
  readings->uvsRaw = ((uint32_t)data[2] << 16) | ((uint32_t)data[1] << 8) | data[0];
  return true;
}

static void Lis2dw12Init(void)
{
  uint8_t whoAmI = 0U;

  if (I2cReadReg(LIS2DW12_ADDR, LIS2DW12_WHO_AM_I_REG, &whoAmI, 1U) != HAL_OK)
  {
    return;
  }
  if (whoAmI != LIS2DW12_WHO_AM_I_VALUE)
  {
    return;
  }

  if ((I2cWriteReg(LIS2DW12_ADDR, LIS2DW12_CTRL6, 0x00U) == HAL_OK) &&
      (I2cWriteReg(LIS2DW12_ADDR, LIS2DW12_CTRL1, 0x34U) == HAL_OK))
  {
    Lis2dw12Initialized = true;
    HAL_Delay(50U);
  }
}

static bool Lis2dw12ReadAccel(SensorBoardReadings_t *readings)
{
  uint8_t data[6];
  int16_t rawX;
  int16_t rawY;
  int16_t rawZ;

  if (Lis2dw12Initialized == false)
  {
    return false;
  }
  if (I2cReadReg(LIS2DW12_ADDR, LIS2DW12_OUT_X_L, data, sizeof(data)) != HAL_OK)
  {
    return false;
  }

  rawX = (int16_t)(((uint16_t)data[1] << 8) | data[0]);
  rawY = (int16_t)(((uint16_t)data[3] << 8) | data[2]);
  rawZ = (int16_t)(((uint16_t)data[5] << 8) | data[4]);

  readings->accelXmg = (int16_t)(((int32_t)(rawX >> 2) * 244L) / 1000L);
  readings->accelYmg = (int16_t)(((int32_t)(rawY >> 2) * 244L) / 1000L);
  readings->accelZmg = (int16_t)(((int32_t)(rawZ >> 2) * 244L) / 1000L);
  return true;
}

static void Bme680Init(void)
{
  uint8_t chipId = 0U;
  uint8_t runGas;

  if (I2cWriteReg(BME680_ADDR, BME680_RESET_REG, BME680_RESET_CMD) != HAL_OK)
  {
    return;
  }
  HAL_Delay(10U);

  if (I2cReadReg(BME680_ADDR, BME680_CHIP_ID_REG, &chipId, 1U) != HAL_OK)
  {
    return;
  }
  if (chipId != BME680_CHIP_ID_VALUE)
  {
    return;
  }

  (void)I2cReadReg(BME680_ADDR, BME680_VARIANT_ID_REG, &Bme680Calib.variantId, 1U);
  if (Bme680ReadCalibration() == false)
  {
    return;
  }

  if ((I2cWriteReg(BME680_ADDR, BME680_CTRL_HUM_REG, 0x02U) != HAL_OK) ||
      (I2cWriteReg(BME680_ADDR, BME680_CTRL_MEAS_REG, 0x4CU) != HAL_OK) ||
      (I2cWriteReg(BME680_ADDR, BME680_CONFIG_REG, 0x00U) != HAL_OK) ||
      (I2cWriteReg(BME680_ADDR, BME680_CTRL_GAS_0_REG, 0x00U) != HAL_OK) ||
      (I2cWriteReg(BME680_ADDR, BME680_RES_HEAT0_REG, Bme680CalcResHeat(300U)) != HAL_OK) ||
      (I2cWriteReg(BME680_ADDR, BME680_GAS_WAIT0_REG, Bme680CalcGasWait(100U)) != HAL_OK))
  {
    return;
  }

  runGas = (Bme680Calib.variantId == 1U) ? 0x20U : 0x10U;
  if (I2cWriteReg(BME680_ADDR, BME680_CTRL_GAS_1_REG, runGas) == HAL_OK)
  {
    Bme680Initialized = true;
  }
}

static bool Bme680Read(SensorBoardReadings_t *readings)
{
  uint8_t ctrlMeas;
  uint8_t data[17];
  uint8_t status;
  uint8_t gasRange;
  uint32_t adcTemp;
  uint32_t adcPres;
  uint16_t adcHum;
  uint16_t adcGas;
  int16_t tempCentiC;
  uint32_t humidityMilliPct;
  uint32_t pressurePa;
  uint32_t gasOhms;
  uint32_t gasKOhms;

  if (Bme680Initialized == false)
  {
    return false;
  }

  if (I2cReadReg(BME680_ADDR, BME680_CTRL_MEAS_REG, &ctrlMeas, 1U) != HAL_OK)
  {
    return false;
  }
  ctrlMeas &= (uint8_t)~0x03U;
  if (I2cWriteReg(BME680_ADDR, BME680_CTRL_MEAS_REG, ctrlMeas) != HAL_OK)
  {
    return false;
  }
  if (I2cWriteReg(BME680_ADDR, BME680_CTRL_MEAS_REG, (uint8_t)(ctrlMeas | 0x01U)) != HAL_OK)
  {
    return false;
  }

  HAL_Delay(150U);

  if (I2cReadReg(BME680_ADDR, BME680_FIELD0_REG, data, sizeof(data)) != HAL_OK)
  {
    return false;
  }

  status = data[0] & BME680_NEW_DATA_MASK;
  if (Bme680Calib.variantId == 1U)
  {
    status |= data[16] & (BME680_GAS_VALID_MASK | BME680_HEAT_STAB_MASK);
    adcGas = (uint16_t)(((uint16_t)data[15] * 4U) | ((uint16_t)data[16] / 64U));
    gasRange = data[16] & BME680_GAS_RANGE_MASK;
  }
  else
  {
    status |= data[14] & (BME680_GAS_VALID_MASK | BME680_HEAT_STAB_MASK);
    adcGas = (uint16_t)(((uint16_t)data[13] * 4U) | ((uint16_t)data[14] / 64U));
    gasRange = data[14] & BME680_GAS_RANGE_MASK;
  }
  if ((status & BME680_NEW_DATA_MASK) == 0U)
  {
    return false;
  }

  adcPres = ((uint32_t)data[2] * 4096UL) | ((uint32_t)data[3] * 16UL) | ((uint32_t)data[4] / 16UL);
  adcTemp = ((uint32_t)data[5] * 4096UL) | ((uint32_t)data[6] * 16UL) | ((uint32_t)data[7] / 16UL);
  adcHum = (uint16_t)(((uint16_t)data[8] << 8) | data[9]);

  tempCentiC = Bme680CalcTemperature(adcTemp);
  pressurePa = Bme680CalcPressure(adcPres);
  humidityMilliPct = Bme680CalcHumidity(adcHum);
  gasOhms = (Bme680Calib.variantId == 1U) ? Bme680CalcGasResistanceHigh(adcGas, gasRange) :
                                            Bme680CalcGasResistanceLow(adcGas, gasRange);
  gasKOhms = (gasOhms + 500UL) / 1000UL;
  if (gasKOhms > 65535UL)
  {
    gasKOhms = 65535UL;
  }

  if (readings->scd41Valid == false)
  {
    readings->temperatureDeciC = (int16_t)(tempCentiC / 10);
    readings->humidityPct = (uint16_t)((humidityMilliPct + 500UL) / 1000UL);
  }
  if (readings->lps22hhValid == false)
  {
    readings->pressureDeciHPa = (uint16_t)((pressurePa + 5UL) / 10UL);
  }
  readings->bme680GasKOhms = (uint16_t)gasKOhms;
  return true;
}

static bool Bme680ReadCalibration(void)
{
  uint8_t coeff[42];

  if (I2cReadReg(BME680_ADDR, BME680_COEFF1_REG, coeff, 23U) != HAL_OK)
  {
    return false;
  }
  if (I2cReadReg(BME680_ADDR, BME680_COEFF2_REG, &coeff[23], 14U) != HAL_OK)
  {
    return false;
  }
  if (I2cReadReg(BME680_ADDR, BME680_COEFF3_REG, &coeff[37], 5U) != HAL_OK)
  {
    return false;
  }

  Bme680Calib.parT2 = (int16_t)(((uint16_t)coeff[1] << 8) | coeff[0]);
  Bme680Calib.parT3 = (int8_t)coeff[2];
  Bme680Calib.parP1 = (uint16_t)(((uint16_t)coeff[5] << 8) | coeff[4]);
  Bme680Calib.parP2 = (int16_t)(((uint16_t)coeff[7] << 8) | coeff[6]);
  Bme680Calib.parP3 = (int8_t)coeff[8];
  Bme680Calib.parP4 = (int16_t)(((uint16_t)coeff[11] << 8) | coeff[10]);
  Bme680Calib.parP5 = (int16_t)(((uint16_t)coeff[13] << 8) | coeff[12]);
  Bme680Calib.parP7 = (int8_t)coeff[14];
  Bme680Calib.parP6 = (int8_t)coeff[15];
  Bme680Calib.parP8 = (int16_t)(((uint16_t)coeff[19] << 8) | coeff[18]);
  Bme680Calib.parP9 = (int16_t)(((uint16_t)coeff[21] << 8) | coeff[20]);
  Bme680Calib.parP10 = coeff[22];
  Bme680Calib.parH2 = (uint16_t)(((uint16_t)coeff[23] << 4) | (coeff[24] >> 4));
  Bme680Calib.parH1 = (uint16_t)(((uint16_t)coeff[25] << 4) | (coeff[24] & 0x0FU));
  Bme680Calib.parH3 = (int8_t)coeff[26];
  Bme680Calib.parH4 = (int8_t)coeff[27];
  Bme680Calib.parH5 = (int8_t)coeff[28];
  Bme680Calib.parH6 = coeff[29];
  Bme680Calib.parH7 = (int8_t)coeff[30];
  Bme680Calib.parT1 = (uint16_t)(((uint16_t)coeff[32] << 8) | coeff[31]);
  Bme680Calib.parGh2 = (int16_t)(((uint16_t)coeff[34] << 8) | coeff[33]);
  Bme680Calib.parGh1 = (int8_t)coeff[35];
  Bme680Calib.parGh3 = (int8_t)coeff[36];
  Bme680Calib.resHeatVal = (int8_t)coeff[37];
  Bme680Calib.resHeatRange = (uint8_t)((coeff[39] & 0x30U) / 16U);
  Bme680Calib.rangeSwErr = (int8_t)((int8_t)(coeff[41] & 0xF0U) / 16);
  return true;
}

static int16_t Bme680CalcTemperature(uint32_t tempAdc)
{
  int64_t var1;
  int64_t var2;
  int64_t var3;

  var1 = ((int32_t)tempAdc >> 3) - ((int32_t)Bme680Calib.parT1 << 1);
  var2 = (var1 * (int32_t)Bme680Calib.parT2) >> 11;
  var3 = ((var1 >> 1) * (var1 >> 1)) >> 12;
  var3 = (var3 * ((int32_t)Bme680Calib.parT3 << 4)) >> 14;
  Bme680Calib.tFine = (int32_t)(var2 + var3);
  return (int16_t)(((Bme680Calib.tFine * 5L) + 128L) >> 8);
}

static uint32_t Bme680CalcPressure(uint32_t presAdc)
{
  int32_t var1;
  int32_t var2;
  int32_t var3;
  int32_t pressureComp;
  const int32_t presOvfCheck = 0x40000000L;

  var1 = (Bme680Calib.tFine >> 1) - 64000L;
  var2 = ((((var1 >> 2) * (var1 >> 2)) >> 11) * (int32_t)Bme680Calib.parP6) >> 2;
  var2 = var2 + ((var1 * (int32_t)Bme680Calib.parP5) << 1);
  var2 = (var2 >> 2) + ((int32_t)Bme680Calib.parP4 << 16);
  var1 = (((((var1 >> 2) * (var1 >> 2)) >> 13) * ((int32_t)Bme680Calib.parP3 << 5)) >> 3) +
         (((int32_t)Bme680Calib.parP2 * var1) >> 1);
  var1 = var1 >> 18;
  var1 = ((32768L + var1) * (int32_t)Bme680Calib.parP1) >> 15;
  if (var1 == 0L)
  {
    return 0UL;
  }

  pressureComp = 1048576L - (int32_t)presAdc;
  pressureComp = (int32_t)((pressureComp - (var2 >> 12)) * 3125UL);
  if (pressureComp >= presOvfCheck)
  {
    pressureComp = (pressureComp / var1) << 1;
  }
  else
  {
    pressureComp = (pressureComp << 1) / var1;
  }

  var1 = ((int32_t)Bme680Calib.parP9 * (int32_t)(((pressureComp >> 3) * (pressureComp >> 3)) >> 13)) >> 12;
  var2 = ((int32_t)(pressureComp >> 2) * (int32_t)Bme680Calib.parP8) >> 13;
  var3 = ((int32_t)(pressureComp >> 8) * (int32_t)(pressureComp >> 8) *
          (int32_t)(pressureComp >> 8) * (int32_t)Bme680Calib.parP10) >> 17;
  pressureComp = pressureComp + ((var1 + var2 + var3 + ((int32_t)Bme680Calib.parP7 << 7)) >> 4);
  if (pressureComp < 0L)
  {
    return 0UL;
  }
  return (uint32_t)pressureComp;
}

static uint32_t Bme680CalcHumidity(uint16_t humAdc)
{
  int32_t var1;
  int32_t var2;
  int32_t var3;
  int32_t var4;
  int32_t var5;
  int32_t var6;
  int32_t tempScaled;
  int32_t calcHum;

  tempScaled = ((Bme680Calib.tFine * 5L) + 128L) >> 8;
  var1 = (int32_t)(humAdc - ((int32_t)Bme680Calib.parH1 * 16L)) -
         (((tempScaled * (int32_t)Bme680Calib.parH3) / 100L) >> 1);
  var2 = ((int32_t)Bme680Calib.parH2 *
          (((tempScaled * (int32_t)Bme680Calib.parH4) / 100L) +
           (((tempScaled * ((tempScaled * (int32_t)Bme680Calib.parH5) / 100L)) >> 6) / 100L) +
           (1L << 14))) >> 10;
  var3 = var1 * var2;
  var4 = (int32_t)Bme680Calib.parH6 << 7;
  var4 = (var4 + ((tempScaled * (int32_t)Bme680Calib.parH7) / 100L)) >> 4;
  var5 = ((var3 >> 14) * (var3 >> 14)) >> 10;
  var6 = (var4 * var5) >> 1;
  calcHum = (((var3 + var6) >> 10) * 1000L) >> 12;
  if (calcHum > 100000L)
  {
    calcHum = 100000L;
  }
  else if (calcHum < 0L)
  {
    calcHum = 0L;
  }
  return (uint32_t)calcHum;
}

static uint32_t Bme680CalcGasResistanceLow(uint16_t gasResAdc, uint8_t gasRange)
{
  int64_t var1;
  int64_t var2;
  int64_t var3;
  static const uint32_t lookupTable1[16] =
  {
    2147483647UL, 2147483647UL, 2147483647UL, 2147483647UL,
    2147483647UL, 2126008810UL, 2147483647UL, 2130303777UL,
    2147483647UL, 2147483647UL, 2143188679UL, 2136746228UL,
    2147483647UL, 2126008810UL, 2147483647UL, 2147483647UL
  };
  static const uint32_t lookupTable2[16] =
  {
    4096000000UL, 2048000000UL, 1024000000UL, 512000000UL,
    255744255UL, 127110228UL, 64000000UL, 32258064UL,
    16016016UL, 8000000UL, 4000000UL, 2000000UL,
    1000000UL, 500000UL, 250000UL, 125000UL
  };

  gasRange &= 0x0FU;
  var1 = ((1340LL + (5LL * (int64_t)Bme680Calib.rangeSwErr)) *
          (int64_t)lookupTable1[gasRange]) >> 16;
  var2 = (((int64_t)gasResAdc << 15) - 16777216LL) + var1;
  if (var2 == 0LL)
  {
    return 0UL;
  }
  var3 = ((int64_t)lookupTable2[gasRange] * var1) >> 9;
  return (uint32_t)((var3 + (var2 >> 1)) / var2);
}

static uint32_t Bme680CalcGasResistanceHigh(uint16_t gasResAdc, uint8_t gasRange)
{
  uint32_t var1;
  int32_t var2;

  gasRange &= 0x0FU;
  var1 = 262144UL >> gasRange;
  var2 = (int32_t)gasResAdc - 512L;
  var2 *= 3L;
  var2 = 4096L + var2;
  if (var2 <= 0L)
  {
    return 0UL;
  }
  return ((10000UL * var1) / (uint32_t)var2) * 100UL;
}

static uint8_t Bme680CalcResHeat(uint16_t tempC)
{
  int32_t var1;
  int32_t var2;
  int32_t var3;
  int32_t var4;
  int32_t var5;
  int32_t heatrResX100;

  if (tempC > 400U)
  {
    tempC = 400U;
  }

  var1 = (((int32_t)25 * (int32_t)Bme680Calib.parGh3) / 1000L) * 256L;
  var2 = ((int32_t)Bme680Calib.parGh1 + 784L) *
         ((((((int32_t)Bme680Calib.parGh2 + 154009L) * (int32_t)tempC * 5L) / 100L) + 3276800L) / 10L);
  var3 = var1 + (var2 / 2L);
  var4 = var3 / ((int32_t)Bme680Calib.resHeatRange + 4L);
  var5 = (131L * (int32_t)Bme680Calib.resHeatVal) + 65536L;
  if (var5 == 0L)
  {
    return 0U;
  }
  heatrResX100 = (((var4 / var5) - 250L) * 34L);
  return (uint8_t)((heatrResX100 + 50L) / 100L);
}

static uint8_t Bme680CalcGasWait(uint16_t durationMs)
{
  uint8_t factor = 0U;

  if (durationMs >= 0x0FC0U)
  {
    return 0xFFU;
  }
  while (durationMs > 0x003FU)
  {
    durationMs /= 4U;
    factor++;
  }
  return (uint8_t)(durationMs + ((uint16_t)factor * 64U));
}

static void Scd41StartPeriodicMeasurement(void)
{
  if (Scd41Command(0x21B1U) == HAL_OK)
  {
    Scd41Started = true;
    Scd41StartTick = HAL_GetTick();
  }
}

static void Scd41StopPeriodicMeasurement(void)
{
  (void)Scd41Command(0x3F86U);
  HAL_Delay(500U);
  Scd41Started = false;
  LastReadings.scd41Valid = false;
}

static bool Scd41DataReady(void)
{
  uint8_t data[3];
  uint16_t status;

  if (Scd41Command(0xE4B8U) != HAL_OK)
  {
    return false;
  }

  HAL_Delay(2U);

  if (HAL_I2C_Master_Receive(&hi2c1, SCD41_ADDR, data, sizeof(data), SENSOR_I2C_TIMEOUT) != HAL_OK)
  {
    return false;
  }

  if (Scd41Crc(&data[0]) != data[2])
  {
    return false;
  }

  status = U16Be(&data[0]);
  return ((status & 0x07FFU) != 0U);
}

static bool Scd41ReadMeasurement(SensorBoardReadings_t *readings)
{
  uint8_t data[9];
  uint16_t rawCo2;
  uint16_t rawTemp;
  uint16_t rawHumidity;
  int32_t tempDeciC;
  uint32_t humidityPct;

  if (Scd41Command(0xEC05U) != HAL_OK)
  {
    return false;
  }

  HAL_Delay(2U);

  if (HAL_I2C_Master_Receive(&hi2c1, SCD41_ADDR, data, sizeof(data), SENSOR_I2C_TIMEOUT) != HAL_OK)
  {
    return false;
  }

  if ((Scd41Crc(&data[0]) != data[2]) ||
      (Scd41Crc(&data[3]) != data[5]) ||
      (Scd41Crc(&data[6]) != data[8]))
  {
    return false;
  }

  rawCo2 = U16Be(&data[0]);
  rawTemp = U16Be(&data[3]);
  rawHumidity = U16Be(&data[6]);

  tempDeciC = -450L + ((1750L * (int32_t)rawTemp) / 65535L);
  humidityPct = ((100UL * (uint32_t)rawHumidity) + 32767UL) / 65535UL;

  readings->co2Ppm = rawCo2;
  readings->temperatureDeciC = (int16_t)tempDeciC;
  readings->humidityPct = (uint16_t)humidityPct;
  return true;
}

static HAL_StatusTypeDef Scd41Command(uint16_t command)
{
  uint8_t cmd[2];

  cmd[0] = (uint8_t)(command >> 8);
  cmd[1] = (uint8_t)(command & 0xFFU);
  return HAL_I2C_Master_Transmit(&hi2c1, SCD41_ADDR, cmd, sizeof(cmd), SENSOR_I2C_TIMEOUT);
}

static uint8_t Scd41Crc(const uint8_t *data)
{
  uint8_t crc = 0xFFU;

  for (uint8_t i = 0U; i < 2U; i++)
  {
    crc ^= data[i];
    for (uint8_t bit = 0U; bit < 8U; bit++)
    {
      if ((crc & 0x80U) != 0U)
      {
        crc = (uint8_t)((crc << 1) ^ 0x31U);
      }
      else
      {
        crc <<= 1;
      }
    }
  }
  return crc;
}

static uint16_t U16Be(const uint8_t *data)
{
  return (uint16_t)(((uint16_t)data[0] << 8) | data[1]);
}
