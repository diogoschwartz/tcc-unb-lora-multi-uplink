/* USER CODE BEGIN Header */
/**
  ******************************************************************************
  * @file    lora_app.c
  * @author  MCD Application Team
  * @brief   Application of the LRWAN Middleware
  ******************************************************************************
  * @attention
  *
  * Copyright (c) 2021 STMicroelectronics.
  * All rights reserved.
  *
  * This software is licensed under terms that can be found in the LICENSE file
  * in the root directory of this software component.
  * If no LICENSE file comes with this software, it is provided AS-IS.
  *
  ******************************************************************************
  */
/* USER CODE END Header */

#include "platform.h"
#include "sys_app.h"
#include "lora_app.h"
#include "stm32_seq.h"
#include "stm32_timer.h"
#include "utilities_def.h"
#include "app_version.h"
#include "lorawan_version.h"
#include "subghz_phy_version.h"
#include "lora_info.h"
#include "LmHandler.h"
#include "lora_command.h"
#include "lora_at.h"
#include "LoRaMac.h"
#include "flash_if.h"

/* USER CODE BEGIN Includes */
#include "sensor_board.h"

/* USER CODE END Includes */

/* USER CODE BEGIN EV */

/* USER CODE END EV */

/* USER CODE BEGIN PTD */

/* USER CODE END PTD */

#define LED_PERIOD_TIME 500

/* USER CODE BEGIN PD */
#define AUTO_JOIN_RETRY_TIME 15000U
#define AUTO_SENSOR_PERIOD_TIME 5000U
#define AUTO_SENSOR_RETRY_TIME  1000U
#define AUTO_SENSOR_RETRY_MAX_TIME 60000U
#define APP_WATCHDOG_PERIOD_TIME 1000U
#define APP_WATCHDOG_TX_MULTIPLIER 3U

#define TELECOMMAND_PORT          10U

#define TC_CMD_SET_INTERVAL       0x01U
#define TC_CMD_SET_TXPOWER        0x02U
#define TC_CMD_SET_DATARATE       0x03U
#define TC_CMD_SET_ADR            0x04U
#define TC_CMD_SET_CONFIRMED      0x05U
#define TC_CMD_FORCE_SEND         0x06U
#define TC_CMD_RESET              0x07U
#define TC_CMD_SET_NBTRANS        0x08U
#define TC_CMD_SET_CHANNEL        0x09U

#define TC_INTERVAL_MIN_S         5U
#define TC_INTERVAL_MAX_S         3600U
#define TC_TXPOWER_MAX            7U
#define TC_DATARATE_MAX           6U
#define TC_NBTRANS_MIN            1U
#define TC_NBTRANS_MAX            15U

#define TC_STATUS_OK              0U
#define TC_STATUS_INVALID_LENGTH  1U
#define TC_STATUS_INVALID_VALUE   2U
#define TC_STATUS_APPLY_FAILED    3U

#define CONFIG_REPORT_TYPE        0x80U
#define CONFIG_REPORT_SIZE        18U
#define CONFIG_REPORT_RETRY_TIME  1000U
#define APP_WATCHDOG_BUSY_LIMIT   3U

#ifndef EXPERIMENT_BOOT_REPORTS
#define EXPERIMENT_BOOT_REPORTS   3U
#endif

#ifndef EXPERIMENT_DEFAULT_TX_POWER_INDEX
#define EXPERIMENT_DEFAULT_TX_POWER_INDEX 7U
#endif

#define EXPERIMENT_NORMAL_CHANNEL_MASK 0x0007U

#ifndef EXPERIMENT_DUTY_CYCLE_ENABLED
#define EXPERIMENT_DUTY_CYCLE_ENABLED 0U
#endif

#define PAYLOAD_MODE_EXPERIMENT   0U
#define PAYLOAD_MODE_SENSOR       1U

#ifndef EXPERIMENT_PAYLOAD_MODE
#define EXPERIMENT_PAYLOAD_MODE   PAYLOAD_MODE_EXPERIMENT
#endif

#ifndef EXPERIMENT_PAYLOAD_SIZE
#define EXPERIMENT_PAYLOAD_SIZE   38U
#endif

#ifndef EXPERIMENT_NODE_ID
#define EXPERIMENT_NODE_ID        3U
#endif

#ifndef EXPERIMENT_AUTO_CONFIRMED
#define EXPERIMENT_AUTO_CONFIRMED 0U
#endif

#ifndef EXPERIMENT_RX_MAX_ERROR_MS
#define EXPERIMENT_RX_MAX_ERROR_MS 100U
#endif

#define EXPERIMENT_PAYLOAD_MAX_SIZE 128U
#define EXPERIMENT_HEADER_SIZE       8U
#define EXPERIMENT_ENV_SIZE          38U
#define EXPERIMENT_PROTOCOL_VERSION  1U
#define PAYLOAD_TYPE_SENSOR          1U
#define PAYLOAD_TYPE_EXPERIMENT      2U

#define EXPERIMENT_FLAG_TIME_VALID        0x01U
#define EXPERIMENT_FLAG_SENSOR_DATA_VALID 0x02U
#define EXPERIMENT_FLAG_BATTERY_VALID     0x04U

#define SENSOR_VALID_TEMP_HUMIDITY   0x01U
#define SENSOR_VALID_CO2             0x02U
#define SENSOR_VALID_PRESSURE        0x04U
#define SENSOR_VALID_LIGHT_UV        0x08U
#define SENSOR_VALID_ACCEL           0x10U
#define SENSOR_VALID_BME680_GAS      0x20U

#define SENSOR_PLACEHOLDER_SOIL_MOISTURE  0U
#define SENSOR_PLACEHOLDER_BATTERY_MV     0U

/* USER CODE END PD */

/* USER CODE BEGIN PM */

/* USER CODE END PM */

static void OnJoinRequest(LmHandlerJoinParams_t *joinParams);

static void OnTxData(LmHandlerTxParams_t *params);

static void OnRxData(LmHandlerAppData_t *appData, LmHandlerRxParams_t *params);

static void OnBeaconStatusChange(LmHandlerBeaconParams_t *params);

static void OnSysTimeUpdate(void);

static void OnClassChange(DeviceClass_t deviceClass);

static void OnNvmDataChange(LmHandlerNvmContextStates_t state);

static void OnStoreContextRequest(void *nvm, uint32_t nvm_size);

static void OnRestoreContextRequest(void *nvm, uint32_t nvm_size);

static void OnMacProcessNotify(void);

static void CmdProcessNotify(void);

static void OnTxPeriodicityChanged(uint32_t periodicity);

static void OnTxFrameCtrlChanged(LmHandlerMsgTypes_t isTxConfirmed);

static void OnPingSlotPeriodicityChanged(uint8_t pingSlotPeriodicity);

static void OnSystemReset(void);

/* USER CODE BEGIN PFP */

static void AutoSensorsTask(void);

static void OnAutoJoinTimerEvent(void *context);

static void OnAutoSensorTimerEvent(void *context);

static void OnConfigReportRetryTimerEvent(void *context);

static void OnAppWatchdogTimerEvent(void *context);

static void StoreContextTask(void);

static void ConfigReportTask(void);

static void AppWatchdogTask(void);

static uint8_t BuildAutoPayload(uint32_t sourcePacketSeq, uint8_t *payloadType);

static uint8_t BuildExperimentPayload(uint8_t *buffer, uint8_t maxSize, uint32_t sourcePacketSeq);

static uint8_t BuildSensorPayload(uint8_t *buffer, uint8_t maxSize, uint32_t sourcePacketSeq);

static void WriteExperimentHeader(uint8_t *buffer, uint32_t sourcePacketSeq, uint8_t payloadType, uint8_t flags);

static void ScheduleConfigReport(uint8_t command, uint8_t status);
static void ScheduleConfigReportRetry(const char *reason);
static void BuildConfigReport(void);
static void ScheduleAutoSensorTimer(uint32_t delayMs, const char *reason);
static void EnsureAutoSensorTimer(uint32_t delayMs, const char *reason);
static void ScheduleAutoSensorRetry(LmHandlerErrorStatus_t status, const char *source);
static void NoteTxAttempt(void);
static void NoteTxSuccess(void);
static bool SetChannelsNbTrans(uint8_t nbTrans);
static bool SetSystemMaxRxError(uint32_t maxRxErrorMs);
static uint16_t GetSystemMaxRxError(void);
static bool ApplyChannelMask(uint16_t mask);
static uint16_t GetChannelMask(void);
static void ReapplyChannel(void);
static void WriteU16Le(uint8_t *buffer, uint16_t value);
static void WriteU16Be(uint8_t *buffer, uint16_t value);
static void WriteU32Le(uint8_t *buffer, uint32_t value);

static void OnTxTimerLedEvent(void *context);

static void OnRxTimerLedEvent(void *context);

static void OnJoinTimerLedEvent(void *context);

static void ProcessTelecommand(LmHandlerAppData_t *appData);

/* USER CODE END PFP */

static LmHandlerCallbacks_t LmHandlerCallbacks =
{
  .GetBatteryLevel =              GetBatteryLevel,
  .GetTemperature =               GetTemperatureLevel,
  .GetUniqueId =                  GetUniqueId,
  .GetDevAddr =                   GetDevAddr,
  .OnRestoreContextRequest =      OnRestoreContextRequest,
  .OnStoreContextRequest =        OnStoreContextRequest,
  .OnMacProcess =                 OnMacProcessNotify,
  .OnNvmDataChange =              OnNvmDataChange,
  .OnJoinRequest =                OnJoinRequest,
  .OnTxData =                     OnTxData,
  .OnRxData =                     OnRxData,
  .OnBeaconStatusChange =         OnBeaconStatusChange,
  .OnSysTimeUpdate =              OnSysTimeUpdate,
  .OnClassChange =                OnClassChange,
  .OnTxPeriodicityChanged =       OnTxPeriodicityChanged,
  .OnTxFrameCtrlChanged =         OnTxFrameCtrlChanged,
  .OnPingSlotPeriodicityChanged = OnPingSlotPeriodicityChanged,
  .OnSystemReset =                OnSystemReset,
};

static LmHandlerParams_t LmHandlerParams =
{
  .ActiveRegion =             ACTIVE_REGION,
  .DefaultClass =             CLASS_A,
  .AdrEnable =                LORAWAN_ADR_STATE,
  .TxDatarate =               LORAWAN_DEFAULT_DATA_RATE,
  .TxPower =                  LORAWAN_DEFAULT_TX_POWER,
  .PingSlotPeriodicity =      LORAWAN_DEFAULT_PING_SLOT_PERIODICITY,
  .RxBCTimeout =              LORAWAN_DEFAULT_CLASS_B_C_RESP_TIMEOUT
};

/* USER CODE BEGIN PV */

static UTIL_TIMER_Object_t TxLedTimer;

static UTIL_TIMER_Object_t RxLedTimer;

static UTIL_TIMER_Object_t JoinLedTimer;

static uint8_t FLASH_RAM_buffer[FLASH_IF_BUFFER_SIZE];

static UTIL_TIMER_Object_t AutoJoinTimer;
static UTIL_TIMER_Object_t AutoSensorTimer;
static UTIL_TIMER_Object_t ConfigReportRetryTimer;
static UTIL_TIMER_Object_t AppWatchdogTimer;
static bool AutoJoinInProgress;
static bool AutoSendInProgress;
static bool ConfigReportPending;
static bool ConfigReportSendInProgress;
static uint8_t BootReportsRemaining = EXPERIMENT_BOOT_REPORTS;
static uint8_t BootReportIndex;
static bool FixedChannelEnabled;
static uint8_t FixedChannel;
static bool ChannelRestorePending;
static bool ResetAfterConfigReport;
static uint8_t ButtonSensorPayload[EXPERIMENT_PAYLOAD_MAX_SIZE];
static uint8_t ConfigReportPayload[CONFIG_REPORT_SIZE];
static SensorBoardReadings_t LastSensorReadings;
static uint32_t SourcePacketSeq;
static uint32_t LastQueuedSourceSeq;
static uint32_t LastTxActivityMs;
static uint32_t LastTxSuccessMs;
static uint16_t TelecommandCounter;
static uint8_t LastTelecommand;
static uint8_t LastTelecommandStatus;
static uint8_t AppNbTrans = 1U;
static uint8_t WatchdogBusyRecoverCount;

static uint32_t AutoSensorPeriodMs = AUTO_SENSOR_PERIOD_TIME;
static bool AutoSendConfirmed = (EXPERIMENT_AUTO_CONFIRMED != 0U);

/* USER CODE END PV */

/* USER CODE BEGIN EF */

/* USER CODE END EF */

void LoRaWAN_Init(void)
{
  /* USER CODE BEGIN LoRaWAN_Init_LV */
  uint32_t feature_version = 0UL;
  /* USER CODE END LoRaWAN_Init_LV */

  CMD_Init(CmdProcessNotify);

  /* USER CODE BEGIN LoRaWAN_Init_1 */

  APP_LOG(TS_OFF, VLEVEL_M, "APPLICATION_VERSION: V%X.%X.%X\r\n",
          (uint8_t)(APP_VERSION_MAIN),
          (uint8_t)(APP_VERSION_SUB1),
          (uint8_t)(APP_VERSION_SUB2));

  APP_LOG(TS_OFF, VLEVEL_M, "MW_LORAWAN_VERSION:  V%X.%X.%X\r\n",
          (uint8_t)(LORAWAN_VERSION_MAIN),
          (uint8_t)(LORAWAN_VERSION_SUB1),
          (uint8_t)(LORAWAN_VERSION_SUB2));

  APP_LOG(TS_OFF, VLEVEL_M, "MW_RADIO_VERSION:    V%X.%X.%X\r\n",
          (uint8_t)(SUBGHZ_PHY_VERSION_MAIN),
          (uint8_t)(SUBGHZ_PHY_VERSION_SUB1),
          (uint8_t)(SUBGHZ_PHY_VERSION_SUB2));

  LmHandlerGetVersion(LORAMAC_HANDLER_L2_VERSION, &feature_version);
  APP_LOG(TS_OFF, VLEVEL_M, "L2_SPEC_VERSION:     V%X.%X.%X\r\n",
          (uint8_t)(feature_version >> 24),
          (uint8_t)(feature_version >> 16),
          (uint8_t)(feature_version >> 8));

  LmHandlerGetVersion(LORAMAC_HANDLER_REGION_VERSION, &feature_version);
  APP_LOG(TS_OFF, VLEVEL_M, "RP_SPEC_VERSION:     V%X-%X.%X.%X\r\n",
          (uint8_t)(feature_version >> 24),
          (uint8_t)(feature_version >> 16),
          (uint8_t)(feature_version >> 8),
          (uint8_t)(feature_version));

  UTIL_TIMER_Create(&TxLedTimer, LED_PERIOD_TIME, UTIL_TIMER_ONESHOT, OnTxTimerLedEvent, NULL);
  UTIL_TIMER_Create(&RxLedTimer, LED_PERIOD_TIME, UTIL_TIMER_ONESHOT, OnRxTimerLedEvent, NULL);
  UTIL_TIMER_Create(&JoinLedTimer, LED_PERIOD_TIME, UTIL_TIMER_PERIODIC, OnJoinTimerLedEvent, NULL);

  if (FLASH_IF_Init(FLASH_RAM_buffer) != FLASH_IF_OK)
  {
    Error_Handler();
  }

  /* USER CODE END LoRaWAN_Init_1 */

  UTIL_SEQ_RegTask((1 << CFG_SEQ_Task_LmHandlerProcess), UTIL_SEQ_RFU, LmHandlerProcess);

  UTIL_SEQ_RegTask((1 << CFG_SEQ_Task_Vcom), UTIL_SEQ_RFU, CMD_Process);

  UTIL_SEQ_RegTask((1 << CFG_SEQ_Task_AutoSensors), UTIL_SEQ_RFU, AutoSensorsTask);

  UTIL_SEQ_RegTask((1 << CFG_SEQ_Task_ConfigReport), UTIL_SEQ_RFU, ConfigReportTask);

  UTIL_SEQ_RegTask((1 << CFG_SEQ_Task_AppWatchdog), UTIL_SEQ_RFU, AppWatchdogTask);

  UTIL_SEQ_RegTask((1 << CFG_SEQ_Task_LoRaStoreContextEvent), UTIL_SEQ_RFU, StoreContextTask);

  LoraInfo_Init();

  LmHandlerInit(&LmHandlerCallbacks, APP_VERSION);

  LmHandlerConfigure(&LmHandlerParams);

  /* USER CODE BEGIN LoRaWAN_Init_Last */
  UTIL_TIMER_Start(&JoinLedTimer);

  APP_PPRINTF("ATtention command interface\r\n");
  APP_PPRINTF("AT? to list all available functions\r\n");

  UTIL_TIMER_Create(&AutoJoinTimer, AUTO_JOIN_RETRY_TIME, UTIL_TIMER_ONESHOT, OnAutoJoinTimerEvent, NULL);
  UTIL_TIMER_Create(&AutoSensorTimer, AUTO_SENSOR_PERIOD_TIME, UTIL_TIMER_ONESHOT, OnAutoSensorTimerEvent, NULL);
  UTIL_TIMER_Create(&ConfigReportRetryTimer, CONFIG_REPORT_RETRY_TIME, UTIL_TIMER_ONESHOT, OnConfigReportRetryTimerEvent, NULL);
  UTIL_TIMER_Create(&AppWatchdogTimer, APP_WATCHDOG_PERIOD_TIME, UTIL_TIMER_PERIODIC, OnAppWatchdogTimerEvent, NULL);
  SensorBoard_Init();
  LastTxActivityMs = HAL_GetTick();
  LastTxSuccessMs = LastTxActivityMs;
  (void)SetChannelsNbTrans(AppNbTrans);
  if (SetSystemMaxRxError(EXPERIMENT_RX_MAX_ERROR_MS) == true)
  {
    APP_PRINTF("+AUTO:RX_MAX_ERROR=%u ms confirmed=%u\r\n", (unsigned)EXPERIMENT_RX_MAX_ERROR_MS, AutoSendConfirmed ? 1U : 0U);
  }
  else
  {
    APP_PRINTF("+AUTO:RX_MAX_ERROR set failed\r\n");
  }
  if (LmHandlerSetTxPower((int8_t)EXPERIMENT_DEFAULT_TX_POWER_INDEX) == LORAMAC_HANDLER_SUCCESS)
  {
    APP_PRINTF("+AUTO:TXPOWER=%u (padrao ao ligar)\r\n", (unsigned)EXPERIMENT_DEFAULT_TX_POWER_INDEX);
  }
  else
  {
    APP_PRINTF("+AUTO:TXPOWER set failed\r\n");
  }
  {
    bool dutyCycleOn = true;

    (void)LmHandlerSetDutyCycleEnable(EXPERIMENT_DUTY_CYCLE_ENABLED != 0U);
    (void)LmHandlerGetDutyCycleEnable(&dutyCycleOn);
    APP_PRINTF("+AUTO:DUTYCYCLE=%u (pedido %u)\r\n", dutyCycleOn ? 1U : 0U, (unsigned)EXPERIMENT_DUTY_CYCLE_ENABLED);
  }
  FixedChannelEnabled = false;
  ChannelRestorePending = false;
  if (ApplyChannelMask(EXPERIMENT_NORMAL_CHANNEL_MASK) == true)
  {
    APP_PRINTF("+AUTO:CHANNELS=hopping mask=0x%04X\r\n", (unsigned)GetChannelMask());
  }
  else
  {
    APP_PRINTF("+AUTO:CHANNELS set failed\r\n");
  }
  UTIL_TIMER_Start(&AppWatchdogTimer);
  ScheduleConfigReport(0x00U, TC_STATUS_OK);
  UTIL_SEQ_SetTask((1 << CFG_SEQ_Task_AutoSensors), CFG_SEQ_Prio_0);

  /* USER CODE END LoRaWAN_Init_Last */
}

/* USER CODE BEGIN PB_Callbacks */

/* USER CODE END PB_Callbacks */

/* USER CODE BEGIN PrFD */
static void AutoSensorsTask(void)
{
  if (LmHandlerJoinStatus() != LORAMAC_HANDLER_SET)
  {
    if (AutoJoinInProgress == false)
    {
      AutoJoinInProgress = true;
      APP_PRINTF("+AUTO:JOIN OTAA requested\r\n");
      LmHandlerJoin(ACTIVATION_TYPE_OTAA, false);
    }
    return;
  }

  if ((ConfigReportPending == true) || (ConfigReportSendInProgress == true))
  {
    UTIL_SEQ_SetTask((1 << CFG_SEQ_Task_ConfigReport), CFG_SEQ_Prio_0);
    return;
  }

  if (AutoSendInProgress == true)
  {
    ScheduleAutoSensorRetry(LORAMAC_HANDLER_BUSY_ERROR, "sensor-in-progress");
    return;
  }

  if (LmHandlerIsBusy() == true)
  {
    ScheduleAutoSensorRetry(LORAMAC_HANDLER_BUSY_ERROR, "sensor-mac-busy");
    return;
  }

  if (AutoSendInProgress == false)
  {
    uint32_t nextSourceSeq = SourcePacketSeq + 1UL;
    uint8_t payloadType = PAYLOAD_TYPE_EXPERIMENT;
    uint8_t payloadSize = BuildAutoPayload(nextSourceSeq, &payloadType);
    LmHandlerAppData_t appData =
    {
      .Port = 1,
      .BufferSize = payloadSize,
      .Buffer = ButtonSensorPayload,
    };
    LmHandlerErrorStatus_t status;

    APP_PRINTF("TX seq=%u type=%u size=%u node=%u\r\n",
               (unsigned)nextSourceSeq,
               payloadType,
               payloadSize,
               EXPERIMENT_NODE_ID);
    (void)SetChannelsNbTrans(AppNbTrans);
    ReapplyChannel();
    status = LmHandlerSend(&appData, AutoSendConfirmed ? LORAMAC_HANDLER_CONFIRMED_MSG : LORAMAC_HANDLER_UNCONFIRMED_MSG, false);
    APP_PRINTF("+LMH:SEND port=1 confirmed=%u status=%d\r\n",
               AutoSendConfirmed ? 1U : 0U,
               status);
    if (status == LORAMAC_HANDLER_SUCCESS)
    {
      SourcePacketSeq = nextSourceSeq;
      LastQueuedSourceSeq = nextSourceSeq;
      AutoSendInProgress = true;
      NoteTxAttempt();
      ScheduleAutoSensorTimer(AutoSensorPeriodMs, "sensor-tx-start");
      APP_PRINTF("+AUTO:SEND command queued\r\n");
    }
    else
    {
      APP_PRINTF("+AUTO:SEND command failed, status=%d\r\n", status);
      ScheduleAutoSensorRetry(status, "sensor");
    }
  }
}

static void OnAutoJoinTimerEvent(void *context)
{
  AutoJoinInProgress = false;
  UTIL_SEQ_SetTask((1 << CFG_SEQ_Task_AutoSensors), CFG_SEQ_Prio_0);
}

static void OnAutoSensorTimerEvent(void *context)
{
  UTIL_SEQ_SetTask((1 << CFG_SEQ_Task_AutoSensors), CFG_SEQ_Prio_0);
}

static void OnConfigReportRetryTimerEvent(void *context)
{
  UTIL_SEQ_SetTask((1 << CFG_SEQ_Task_ConfigReport), CFG_SEQ_Prio_0);
}

static void OnAppWatchdogTimerEvent(void *context)
{
  UTIL_SEQ_SetTask((1 << CFG_SEQ_Task_AppWatchdog), CFG_SEQ_Prio_0);
}

static void ConfigReportTask(void)
{
  LmHandlerAppData_t appData =
  {
    .Port = TELECOMMAND_PORT,
    .BufferSize = CONFIG_REPORT_SIZE,
    .Buffer = ConfigReportPayload,
  };
  LmHandlerErrorStatus_t status;

  if ((ConfigReportPending == false) || (ConfigReportSendInProgress == true))
  {
    return;
  }

  if (LmHandlerJoinStatus() != LORAMAC_HANDLER_SET)
  {
    ScheduleConfigReportRetry("not-joined");
    return;
  }

  if (AutoSendInProgress == true)
  {
    ScheduleConfigReportRetry("sensor-in-progress");
    return;
  }

  if (LmHandlerIsBusy() == true)
  {
    APP_PRINTF("+TC:REPORT wait, MAC busy\r\n");
    ScheduleConfigReportRetry("mac-busy");
    return;
  }

  ReapplyChannel();
  BootReportIndex = (BootReportsRemaining > 0U) ? (uint8_t)(EXPERIMENT_BOOT_REPORTS - BootReportsRemaining + 1U) : 0U;
  BuildConfigReport();
  APP_PRINTF("+TC:REPORT command=0x%02X status=%u counter=%u boot=%u/%u\r\n",
             LastTelecommand,
             LastTelecommandStatus,
             TelecommandCounter,
             BootReportIndex,
             (unsigned)EXPERIMENT_BOOT_REPORTS);

  (void)SetChannelsNbTrans(AppNbTrans);
  ReapplyChannel();
  status = LmHandlerSend(&appData, LORAMAC_HANDLER_UNCONFIRMED_MSG, false);
  APP_PRINTF("+LMH:SEND port=%u confirmed=0 status=%d\r\n", TELECOMMAND_PORT, status);
  if (status == LORAMAC_HANDLER_SUCCESS)
  {
    ConfigReportPending = false;
    ConfigReportSendInProgress = true;
    NoteTxAttempt();
  }
  else
  {
    APP_PRINTF("+TC:REPORT send failed, status=%d\r\n", status);
    ScheduleConfigReportRetry("send-failed");
    ScheduleAutoSensorRetry(status, "report");
  }
}

static void ProcessTelecommand(LmHandlerAppData_t *appData)
{
  uint8_t cmd;
  const uint8_t *payload;
  uint8_t payloadSize;
  uint8_t status = TC_STATUS_OK;
  bool sendReport = true;

  if ((appData->Buffer == NULL) || (appData->BufferSize == 0U))
  {
    return;
  }

  cmd = appData->Buffer[0];
  payload = &appData->Buffer[1];
  payloadSize = (uint8_t)(appData->BufferSize - 1U);
  TelecommandCounter++;

  switch (cmd)
  {
    case TC_CMD_SET_INTERVAL:
    {
      uint16_t seconds;

      if (payloadSize < 2U)
      {
        APP_PRINTF("+TC:SET_INTERVAL param error\r\n");
        status = TC_STATUS_INVALID_LENGTH;
        break;
      }
      seconds = (uint16_t)(((uint16_t)payload[0] << 8) | payload[1]);
      if ((seconds < TC_INTERVAL_MIN_S) || (seconds > TC_INTERVAL_MAX_S))
      {
        APP_PRINTF("+TC:SET_INTERVAL out of range (%u-%us)\r\n", TC_INTERVAL_MIN_S, TC_INTERVAL_MAX_S);
        status = TC_STATUS_INVALID_VALUE;
        break;
      }
      AutoSensorPeriodMs = (uint32_t)seconds * 1000UL;
      ScheduleAutoSensorTimer(AutoSensorPeriodMs, "interval");
      APP_PRINTF("+TC:INTERVAL=%us\r\n", seconds);
      break;
    }

    case TC_CMD_SET_TXPOWER:
    {
      if (payloadSize < 1U)
      {
        APP_PRINTF("+TC:SET_TXPOWER param error\r\n");
        status = TC_STATUS_INVALID_LENGTH;
        break;
      }
      if (payload[0] > TC_TXPOWER_MAX)
      {
        APP_PRINTF("+TC:SET_TXPOWER out of range (0-%u)\r\n", TC_TXPOWER_MAX);
        status = TC_STATUS_INVALID_VALUE;
        break;
      }
      if (LmHandlerSetTxPower((int8_t)payload[0]) == LORAMAC_HANDLER_SUCCESS)
      {
        APP_PRINTF("+TC:TXPOWER=%u\r\n", payload[0]);
      }
      else
      {
        APP_PRINTF("+TC:SET_TXPOWER failed\r\n");
        status = TC_STATUS_APPLY_FAILED;
      }
      break;
    }

    case TC_CMD_SET_DATARATE:
    {
      if (payloadSize < 1U)
      {
        APP_PRINTF("+TC:SET_DATARATE param error\r\n");
        status = TC_STATUS_INVALID_LENGTH;
        break;
      }
      if (payload[0] > TC_DATARATE_MAX)
      {
        APP_PRINTF("+TC:SET_DATARATE out of range (DR0-DR%u)\r\n", TC_DATARATE_MAX);
        status = TC_STATUS_INVALID_VALUE;
        break;
      }
      if (LmHandlerSetTxDatarate((int8_t)payload[0]) == LORAMAC_HANDLER_SUCCESS)
      {
        APP_PRINTF("+TC:DATARATE=%u\r\n", payload[0]);
      }
      else
      {
        APP_PRINTF("+TC:SET_DATARATE failed\r\n");
        status = TC_STATUS_APPLY_FAILED;
      }
      break;
    }

    case TC_CMD_SET_ADR:
    {
      if ((payloadSize < 1U) || (payload[0] > 1U))
      {
        APP_PRINTF("+TC:SET_ADR param error\r\n");
        status = (payloadSize < 1U) ? TC_STATUS_INVALID_LENGTH : TC_STATUS_INVALID_VALUE;
        break;
      }
      if (LmHandlerSetAdrEnable(payload[0] != 0U) == LORAMAC_HANDLER_SUCCESS)
      {
        APP_PRINTF("+TC:ADR=%u\r\n", payload[0]);
      }
      else
      {
        APP_PRINTF("+TC:SET_ADR failed\r\n");
        status = TC_STATUS_APPLY_FAILED;
      }
      break;
    }

    case TC_CMD_SET_CONFIRMED:
    {
      if ((payloadSize < 1U) || (payload[0] > 1U))
      {
        APP_PRINTF("+TC:SET_CONFIRMED param error\r\n");
        status = (payloadSize < 1U) ? TC_STATUS_INVALID_LENGTH : TC_STATUS_INVALID_VALUE;
        break;
      }
      AutoSendConfirmed = (payload[0] != 0U);
      APP_PRINTF("+TC:CONFIRMED=%u\r\n", payload[0]);
      break;
    }

    case TC_CMD_FORCE_SEND:
      APP_PRINTF("+TC:FORCE_SEND\r\n");
      UTIL_SEQ_SetTask((1 << CFG_SEQ_Task_AutoSensors), CFG_SEQ_Prio_0);
      break;

    case TC_CMD_RESET:
      APP_PRINTF("+TC:RESET\r\n");
      ResetAfterConfigReport = true;
      break;

    case TC_CMD_SET_NBTRANS:
    {
      if (payloadSize < 1U)
      {
        APP_PRINTF("+TC:SET_NBTRANS param error\r\n");
        status = TC_STATUS_INVALID_LENGTH;
        break;
      }
      if ((payload[0] < TC_NBTRANS_MIN) || (payload[0] > TC_NBTRANS_MAX))
      {
        APP_PRINTF("+TC:SET_NBTRANS out of range (%u-%u)\r\n", TC_NBTRANS_MIN, TC_NBTRANS_MAX);
        status = TC_STATUS_INVALID_VALUE;
        break;
      }
      AppNbTrans = payload[0];
      if (SetChannelsNbTrans(AppNbTrans) == true)
      {
        APP_PRINTF("+TC:NBTRANS=%u\r\n", AppNbTrans);
      }
      else
      {
        APP_PRINTF("+TC:SET_NBTRANS failed\r\n");
        status = TC_STATUS_APPLY_FAILED;
      }
      break;
    }

    case TC_CMD_SET_CHANNEL:
    {
      if (payloadSize < 1U)
      {
        APP_PRINTF("+TC:SET_CHANNEL param error\r\n");
        status = TC_STATUS_INVALID_LENGTH;
        break;
      }
      if ((payload[0] > 2U) && (payload[0] != 0xFFU))
      {
        APP_PRINTF("+TC:SET_CHANNEL out of range (0-2 or 0xFF)\r\n");
        status = TC_STATUS_INVALID_VALUE;
        break;
      }
      if (payload[0] == 0xFFU)
      {
        FixedChannelEnabled = false;
        ChannelRestorePending = true;
        ReapplyChannel();
        APP_PRINTF("+TC:CHANNEL=hopping mask=0x%04X\r\n", (unsigned)GetChannelMask());
      }
      else
      {
        FixedChannel = payload[0];
        FixedChannelEnabled = true;
        ChannelRestorePending = false;
        ReapplyChannel();
        APP_PRINTF("+TC:CHANNEL=fixed %u (868.%u MHz) mask=0x%04X\r\n",
                   (unsigned)FixedChannel, (unsigned)(1U + 2U * FixedChannel), (unsigned)GetChannelMask());
      }
      break;
    }

    default:
      APP_PRINTF("+TC:UNKNOWN_CMD=0x%02X\r\n", cmd);
      status = TC_STATUS_INVALID_VALUE;
      break;
  }

  if (sendReport == true)
  {
    ScheduleConfigReport(cmd, status);
  }
}

static uint8_t BuildAutoPayload(uint32_t sourcePacketSeq, uint8_t *payloadType)
{
  if (EXPERIMENT_PAYLOAD_MODE == PAYLOAD_MODE_EXPERIMENT)
  {
    if (payloadType != NULL)
    {
      *payloadType = PAYLOAD_TYPE_EXPERIMENT;
    }
    return BuildExperimentPayload(ButtonSensorPayload, sizeof(ButtonSensorPayload), sourcePacketSeq);
  }
  if (payloadType != NULL)
  {
    *payloadType = PAYLOAD_TYPE_SENSOR;
  }
  return BuildSensorPayload(ButtonSensorPayload, sizeof(ButtonSensorPayload), sourcePacketSeq);
}

static uint8_t BuildExperimentPayload(uint8_t *buffer, uint8_t maxSize, uint32_t sourcePacketSeq)
{
  uint8_t flags = 0U;
  uint8_t validMask = 0U;
  uint8_t offset = EXPERIMENT_HEADER_SIZE;
  uint8_t payloadSize = EXPERIMENT_PAYLOAD_SIZE;
  int16_t temperatureCx100;
  uint16_t humidityPctX100;
  uint32_t uptimeS;

  if (payloadSize < EXPERIMENT_ENV_SIZE)
  {
    payloadSize = EXPERIMENT_ENV_SIZE;
  }
  if (payloadSize > maxSize)
  {
    payloadSize = maxSize;
  }

  SensorBoard_Read(&LastSensorReadings);

  if ((LastSensorReadings.scd41Valid == true) || (LastSensorReadings.bme680Valid == true))
  {
    validMask |= SENSOR_VALID_TEMP_HUMIDITY;
  }
  if (LastSensorReadings.scd41Valid == true)
  {
    validMask |= SENSOR_VALID_CO2;
  }
  if ((LastSensorReadings.lps22hhValid == true) || (LastSensorReadings.bme680Valid == true))
  {
    validMask |= SENSOR_VALID_PRESSURE;
  }
  if (LastSensorReadings.ltr390Valid == true)
  {
    validMask |= SENSOR_VALID_LIGHT_UV;
  }
  if (LastSensorReadings.lis2dw12Valid == true)
  {
    validMask |= SENSOR_VALID_ACCEL;
  }
  if (LastSensorReadings.bme680Valid == true)
  {
    validMask |= SENSOR_VALID_BME680_GAS;
  }
  if (validMask != 0U)
  {
    flags |= EXPERIMENT_FLAG_SENSOR_DATA_VALID;
  }

  temperatureCx100 = (int16_t)(LastSensorReadings.temperatureDeciC * 10);
  humidityPctX100 = (uint16_t)(LastSensorReadings.humidityPct * 100U);
  uptimeS = HAL_GetTick() / 1000UL;

  WriteExperimentHeader(buffer, sourcePacketSeq, PAYLOAD_TYPE_EXPERIMENT, flags);
  WriteU16Le(&buffer[offset], (uint16_t)temperatureCx100);
  offset += 2U;
  WriteU16Le(&buffer[offset], humidityPctX100);
  offset += 2U;
  WriteU16Le(&buffer[offset], LastSensorReadings.scd41Valid ? LastSensorReadings.co2Ppm : 0U);
  offset += 2U;
  WriteU16Le(&buffer[offset],
             ((LastSensorReadings.lps22hhValid == true) || (LastSensorReadings.bme680Valid == true)) ?
             LastSensorReadings.pressureDeciHPa : 0U);
  offset += 2U;
  WriteU32Le(&buffer[offset], LastSensorReadings.ltr390Valid ? LastSensorReadings.alsRaw : 0UL);
  offset += 4U;
  WriteU32Le(&buffer[offset], LastSensorReadings.ltr390Valid ? LastSensorReadings.uvsRaw : 0UL);
  offset += 4U;
  WriteU16Le(&buffer[offset], LastSensorReadings.lis2dw12Valid ? (uint16_t)LastSensorReadings.accelXmg : 0U);
  offset += 2U;
  WriteU16Le(&buffer[offset], LastSensorReadings.lis2dw12Valid ? (uint16_t)LastSensorReadings.accelYmg : 0U);
  offset += 2U;
  WriteU16Le(&buffer[offset], LastSensorReadings.lis2dw12Valid ? (uint16_t)LastSensorReadings.accelZmg : 0U);
  offset += 2U;
  WriteU16Le(&buffer[offset], LastSensorReadings.bme680Valid ? LastSensorReadings.bme680GasKOhms : 0U);
  offset += 2U;
  buffer[offset++] = LastSensorReadings.presenceMask;
  buffer[offset++] = validMask;
  WriteU32Le(&buffer[offset], uptimeS);
  offset += 4U;

  for (uint8_t i = offset; i < payloadSize; i++)
  {
    buffer[i] = (uint8_t)(i - EXPERIMENT_ENV_SIZE);
  }
  return payloadSize;
}

static uint8_t BuildSensorPayload(uint8_t *buffer, uint8_t maxSize, uint32_t sourcePacketSeq)
{
  uint8_t flags = 0U;
  uint8_t offset = EXPERIMENT_HEADER_SIZE;
  int16_t temperatureCx100;
  uint16_t humidityPctX100;
  uint32_t uptimeS;

  if (maxSize < 20U)
  {
    return 0U;
  }

  SensorBoard_Read(&LastSensorReadings);

  if ((LastSensorReadings.scd41Valid == true) || (LastSensorReadings.bme680Valid == true))
  {
    flags |= EXPERIMENT_FLAG_SENSOR_DATA_VALID;
  }

  temperatureCx100 = (int16_t)(LastSensorReadings.temperatureDeciC * 10);
  humidityPctX100 = (uint16_t)(LastSensorReadings.humidityPct * 100U);
  uptimeS = HAL_GetTick() / 1000UL;

  WriteExperimentHeader(buffer, sourcePacketSeq, PAYLOAD_TYPE_SENSOR, flags);
  WriteU16Le(&buffer[offset], (uint16_t)temperatureCx100);
  offset += 2U;
  WriteU16Le(&buffer[offset], humidityPctX100);
  offset += 2U;
  WriteU16Le(&buffer[offset], SENSOR_PLACEHOLDER_SOIL_MOISTURE);
  offset += 2U;
  WriteU16Le(&buffer[offset], SENSOR_PLACEHOLDER_BATTERY_MV);
  offset += 2U;
  WriteU32Le(&buffer[offset], uptimeS);
  offset += 4U;

  return offset;
}

static void WriteExperimentHeader(uint8_t *buffer, uint32_t sourcePacketSeq, uint8_t payloadType, uint8_t flags)
{
  buffer[0] = EXPERIMENT_PROTOCOL_VERSION;
  buffer[1] = EXPERIMENT_NODE_ID;
  WriteU32Le(&buffer[2], sourcePacketSeq);
  buffer[6] = payloadType;
  buffer[7] = flags;
}

static void ScheduleConfigReport(uint8_t command, uint8_t status)
{
  LastTelecommand = command;
  LastTelecommandStatus = status;
  ConfigReportPending = true;
  UTIL_SEQ_SetTask((1 << CFG_SEQ_Task_ConfigReport), CFG_SEQ_Prio_0);
}

static void ScheduleConfigReportRetry(const char *reason)
{
  (void)UTIL_TIMER_StartWithPeriod(&ConfigReportRetryTimer, CONFIG_REPORT_RETRY_TIME);
  APP_PRINTF("+TC:REPORT retry=%ums reason=%s\r\n", (unsigned)CONFIG_REPORT_RETRY_TIME, reason);
}

static void AppWatchdogTask(void)
{
  uint32_t now = HAL_GetTick();
  uint32_t elapsedMs = now - LastTxSuccessMs;
  uint32_t watchdogLimitMs = AutoSensorPeriodMs * APP_WATCHDOG_TX_MULTIPLIER;
  bool macBusy;

  if (LmHandlerJoinStatus() != LORAMAC_HANDLER_SET)
  {
    return;
  }

  if (elapsedMs > watchdogLimitMs)
  {
    macBusy = LmHandlerIsBusy();
    APP_PRINTF("+APP:WATCHDOG no successful tx for %ums, busy=%u timer=%u auto=%u report=%u recover=%u\r\n",
               (unsigned)elapsedMs,
               macBusy ? 1U : 0U,
               AutoSensorTimer.IsRunning,
               AutoSendInProgress ? 1U : 0U,
               ConfigReportSendInProgress ? 1U : 0U,
               WatchdogBusyRecoverCount);

    if (macBusy == true)
    {
      WatchdogBusyRecoverCount++;
      ScheduleAutoSensorTimer(AUTO_SENSOR_RETRY_TIME, "watchdog-busy");
      if (WatchdogBusyRecoverCount >= APP_WATCHDOG_BUSY_LIMIT)
      {
        APP_PRINTF("+APP:WATCHDOG busy stuck, system reset\r\n");
        NVIC_SystemReset();
      }
      return;
    }

    WatchdogBusyRecoverCount = 0U;
    AutoSendInProgress = false;
    ConfigReportSendInProgress = false;
    LastTxSuccessMs = now;
    LastTxActivityMs = now;
    ScheduleAutoSensorTimer(AUTO_SENSOR_RETRY_TIME, "watchdog");
    if (ConfigReportPending == true)
    {
      UTIL_SEQ_SetTask((1 << CFG_SEQ_Task_ConfigReport), CFG_SEQ_Prio_0);
    }
    else
    {
      UTIL_SEQ_SetTask((1 << CFG_SEQ_Task_AutoSensors), CFG_SEQ_Prio_0);
    }
  }
}

static void BuildConfigReport(void)
{
  int8_t datarate = LmHandlerParams.TxDatarate;
  int8_t txPower = LmHandlerParams.TxPower;
  bool adrEnabled = LmHandlerParams.AdrEnable;
  uint16_t intervalS = (uint16_t)(AutoSensorPeriodMs / 1000UL);
  uint8_t flags = 0U;

  (void)LmHandlerGetTxDatarate(&datarate);
  (void)LmHandlerGetTxPower(&txPower);
  (void)LmHandlerGetAdrEnable(&adrEnabled);

  if (adrEnabled == true)
  {
    flags |= 0x01U;
  }
  if (AutoSendConfirmed == true)
  {
    flags |= 0x02U;
  }

  ConfigReportPayload[0] = CONFIG_REPORT_TYPE;
  ConfigReportPayload[1] = LastTelecommand;
  ConfigReportPayload[2] = LastTelecommandStatus;
  WriteU16Be(&ConfigReportPayload[3], intervalS);
  ConfigReportPayload[5] = (uint8_t)datarate;
  ConfigReportPayload[6] = (uint8_t)txPower;
  ConfigReportPayload[7] = flags;
  WriteU16Be(&ConfigReportPayload[8], TelecommandCounter);
  ConfigReportPayload[10] = AppNbTrans;
  WriteU16Be(&ConfigReportPayload[11], GetSystemMaxRxError());
  ConfigReportPayload[13] = BootReportIndex;
  ConfigReportPayload[14] = (FixedChannelEnabled == true) ? 1U : 0U;
  ConfigReportPayload[15] = (FixedChannelEnabled == true) ? FixedChannel : 0xFFU;
  WriteU16Be(&ConfigReportPayload[16], GetChannelMask());
}

static void ScheduleAutoSensorTimer(uint32_t delayMs, const char *reason)
{
  if (delayMs == 0UL)
  {
    delayMs = AUTO_SENSOR_RETRY_TIME;
  }
  (void)UTIL_TIMER_StartWithPeriod(&AutoSensorTimer, delayMs);
  APP_PRINTF("+AUTO:TIMER=%ums reason=%s\r\n", (unsigned)delayMs, reason);
}

static void EnsureAutoSensorTimer(uint32_t delayMs, const char *reason)
{
  if (AutoSensorTimer.IsRunning == 0U)
  {
    ScheduleAutoSensorTimer(delayMs, reason);
  }
}

static void ScheduleAutoSensorRetry(LmHandlerErrorStatus_t status, const char *source)
{
  uint32_t retryMs = AUTO_SENSOR_RETRY_TIME;

  if (status == LORAMAC_HANDLER_DUTYCYCLE_RESTRICTED)
  {
    retryMs = LmHandlerGetDutyCycleWaitTime();
    if (retryMs < AUTO_SENSOR_RETRY_TIME)
    {
      retryMs = AUTO_SENSOR_RETRY_TIME;
    }
    else
    {
      retryMs += 100UL;
    }
    if (retryMs > AUTO_SENSOR_RETRY_MAX_TIME)
    {
      retryMs = AUTO_SENSOR_RETRY_MAX_TIME;
    }
  }

  APP_PRINTF("+AUTO:RETRY source=%s status=%d delay=%ums\r\n", source, (int)status, (unsigned)retryMs);
  ScheduleAutoSensorTimer(retryMs, source);
}

static void NoteTxAttempt(void)
{
  LastTxActivityMs = HAL_GetTick();
}

static void NoteTxSuccess(void)
{
  LastTxSuccessMs = HAL_GetTick();
  LastTxActivityMs = LastTxSuccessMs;
  WatchdogBusyRecoverCount = 0U;
}

static bool ApplyChannelMask(uint16_t mask)
{
  uint16_t maskBuf[6] = { mask, 0U, 0U, 0U, 0U, 0U };
  MibRequestConfirm_t mibReq;

  mibReq.Type = MIB_CHANNELS_MASK;
  mibReq.Param.ChannelsMask = maskBuf;
  return (LoRaMacMibSetRequestConfirm(&mibReq) == LORAMAC_STATUS_OK);
}

static uint16_t GetChannelMask(void)
{
  MibRequestConfirm_t mibReq;

  mibReq.Type = MIB_CHANNELS_MASK;
  if ((LoRaMacMibGetRequestConfirm(&mibReq) == LORAMAC_STATUS_OK) && (mibReq.Param.ChannelsMask != NULL))
  {
    return mibReq.Param.ChannelsMask[0];
  }
  return 0U;
}

static void ReapplyChannel(void)
{
  if (FixedChannelEnabled == true)
  {
    (void)ApplyChannelMask((uint16_t)(1U << FixedChannel));
  }
  else if (ChannelRestorePending == true)
  {
    if (ApplyChannelMask(EXPERIMENT_NORMAL_CHANNEL_MASK) == true)
    {
      ChannelRestorePending = false;
    }
  }
}

static uint16_t GetSystemMaxRxError(void)
{
  MibRequestConfirm_t mibReq;

  mibReq.Type = MIB_SYSTEM_MAX_RX_ERROR;
  if (LoRaMacMibGetRequestConfirm(&mibReq) == LORAMAC_STATUS_OK)
  {
    return (uint16_t)mibReq.Param.SystemMaxRxError;
  }
  return 0U;
}

static bool SetSystemMaxRxError(uint32_t maxRxErrorMs)
{
  MibRequestConfirm_t mibReq;

  mibReq.Type = MIB_SYSTEM_MAX_RX_ERROR;
  mibReq.Param.SystemMaxRxError = maxRxErrorMs;
  return (LoRaMacMibSetRequestConfirm(&mibReq) == LORAMAC_STATUS_OK);
}

static bool SetChannelsNbTrans(uint8_t nbTrans)
{
  MibRequestConfirm_t mibReq;

  mibReq.Type = MIB_CHANNELS_NB_TRANS;
  mibReq.Param.ChannelsNbTrans = nbTrans;
  if (LoRaMacMibSetRequestConfirm(&mibReq) == LORAMAC_STATUS_OK)
  {
    return true;
  }
  return false;
}

static void WriteU16Le(uint8_t *buffer, uint16_t value)
{
  buffer[0] = (uint8_t)(value & 0xFFU);
  buffer[1] = (uint8_t)(value >> 8);
}

static void WriteU16Be(uint8_t *buffer, uint16_t value)
{
  buffer[0] = (uint8_t)(value >> 8);
  buffer[1] = (uint8_t)(value & 0xFFU);
}

static void WriteU32Le(uint8_t *buffer, uint32_t value)
{
  buffer[0] = (uint8_t)(value & 0xFFUL);
  buffer[1] = (uint8_t)((value >> 8) & 0xFFUL);
  buffer[2] = (uint8_t)((value >> 16) & 0xFFUL);
  buffer[3] = (uint8_t)((value >> 24) & 0xFFUL);
}

static void StoreContextTask(void)
{
  LmHandlerErrorStatus_t status;

  status = LmHandlerNvmDataStore();
  if (status == LORAMAC_HANDLER_SUCCESS)
  {
    APP_PRINTF("+NVM:context stored\r\n");
  }
  else if (status == LORAMAC_HANDLER_NVM_DATA_UP_TO_DATE)
  {
    APP_PRINTF("+NVM:context up to date\r\n");
  }
  else
  {
    APP_PRINTF("+NVM:store failed, status=%d\r\n", status);
  }
}

/* USER CODE END PrFD */

static void OnRxData(LmHandlerAppData_t *appData, LmHandlerRxParams_t *params)
{
  /* USER CODE BEGIN OnRxData_1 */
  if ((appData != NULL) || (params != NULL))
  {
    HAL_GPIO_WritePin(LED1_GPIO_Port, LED1_Pin, GPIO_PIN_SET);

    UTIL_TIMER_Start(&RxLedTimer);

    AT_event_receive(appData, params);

    if ((appData != NULL) && (appData->Port == TELECOMMAND_PORT))
    {
      ProcessTelecommand(appData);
    }
  }
  /* USER CODE END OnRxData_1 */
}

/* USER CODE BEGIN PrFD_LedEvents */
static void OnTxTimerLedEvent(void *context)
{
  HAL_GPIO_WritePin(LED2_GPIO_Port, LED2_Pin, GPIO_PIN_RESET);
}

static void OnRxTimerLedEvent(void *context)
{
  HAL_GPIO_WritePin(LED1_GPIO_Port, LED1_Pin, GPIO_PIN_RESET);
}

static void OnJoinTimerLedEvent(void *context)
{
  HAL_GPIO_TogglePin(LED3_GPIO_Port, LED3_Pin);
}

/* USER CODE END PrFD_LedEvents */

static void OnTxData(LmHandlerTxParams_t *params)
{
  /* USER CODE BEGIN OnTxData_1 */
  if ((params != NULL))
  {
    if (params->IsMcpsConfirm != 0)
    {
      HAL_GPIO_WritePin(LED2_GPIO_Port, LED2_Pin, GPIO_PIN_SET);
      UTIL_TIMER_Start(&TxLedTimer);
      UTIL_SEQ_SetTask((1 << CFG_SEQ_Task_LoRaStoreContextEvent), CFG_SEQ_Prio_0);
      if (params->Status == LORAMAC_EVENT_INFO_STATUS_OK)
      {
        NoteTxSuccess();
      }
      if (ConfigReportSendInProgress == true)
      {
        if (params->Status == LORAMAC_EVENT_INFO_STATUS_OK)
        {
          APP_PRINTF("+TC:REPORT DONE\r\n");
          ConfigReportSendInProgress = false;
          if (BootReportIndex > 0U)
          {
            BootReportsRemaining--;
            if (BootReportsRemaining > 0U)
            {
              ConfigReportPending = true;
            }
          }
          ScheduleAutoSensorTimer(AUTO_SENSOR_RETRY_TIME, "report-done");
          if (ResetAfterConfigReport == true)
          {
            APP_PRINTF("+TC:RESET after report\r\n");
            NVIC_SystemReset();
          }
          if (LastTelecommand == TC_CMD_FORCE_SEND)
          {
            UTIL_SEQ_SetTask((1 << CFG_SEQ_Task_AutoSensors), CFG_SEQ_Prio_0);
          }
        }
        else
        {
          APP_PRINTF("+TC:REPORT ERROR status=%d\r\n", params->Status);
          ConfigReportSendInProgress = false;
          ConfigReportPending = true;
          ScheduleConfigReportRetry("confirm-error");
          ScheduleAutoSensorRetry(LORAMAC_HANDLER_ERROR, "report-confirm");
        }
      }
      else if (AutoSendInProgress == true)
      {
        if (params->Status == LORAMAC_EVENT_INFO_STATUS_OK)
        {
          APP_PRINTF("TX DONE seq=%u\r\n", (unsigned)LastQueuedSourceSeq);
        }
        else
        {
          APP_PRINTF("TX ERROR seq=%u status=%d\r\n", (unsigned)LastQueuedSourceSeq, (int)params->Status);
        }
        AutoSendInProgress = false;
        EnsureAutoSensorTimer(AUTO_SENSOR_RETRY_TIME, "sensor-done");
      }
      else
      {
        APP_PRINTF("+AUTO:TX confirm without app owner status=%d\r\n", params->Status);
        EnsureAutoSensorTimer(AUTO_SENSOR_RETRY_TIME, "tx-confirm");
      }
    }
    AT_event_confirm(params);
  }
  /* USER CODE END OnTxData_1 */
}

static void OnJoinRequest(LmHandlerJoinParams_t *joinParams)
{
  /* USER CODE BEGIN OnJoinRequest_1 */
  if (joinParams != NULL)
  {
    if (joinParams->Status == LORAMAC_HANDLER_SUCCESS)
    {
      UTIL_TIMER_Stop(&JoinLedTimer);
      HAL_GPIO_WritePin(LED3_GPIO_Port, LED3_Pin, GPIO_PIN_RESET);
      AutoJoinInProgress = false;
      AutoSendInProgress = false;
      UTIL_TIMER_Stop(&AutoJoinTimer);
      (void)SetChannelsNbTrans(AppNbTrans);
      UTIL_SEQ_SetTask((1 << CFG_SEQ_Task_AutoSensors), CFG_SEQ_Prio_0);

    }
    else
    {
      AutoJoinInProgress = false;
      UTIL_TIMER_Start(&AutoJoinTimer);
    }
    AT_event_join(joinParams);
    UTIL_SEQ_SetTask((1 << CFG_SEQ_Task_LoRaStoreContextEvent), CFG_SEQ_Prio_0);
  }
  /* USER CODE END OnJoinRequest_1 */
}

static void OnBeaconStatusChange(LmHandlerBeaconParams_t *params)
{
  /* USER CODE BEGIN OnBeaconStatusChange_1 */
  if (params != NULL)
  {
    AT_event_Beacon(params);
  }
  /* USER CODE END OnBeaconStatusChange_1 */
}

static void OnSysTimeUpdate(void)
{
  /* USER CODE BEGIN OnSysTimeUpdate_1 */

  /* USER CODE END OnSysTimeUpdate_1 */
}

static void OnClassChange(DeviceClass_t deviceClass)
{
  /* USER CODE BEGIN OnClassChange_1 */
  AT_event_ClassUpdate(deviceClass);
  /* USER CODE END OnClassChange_1 */
}

static void CmdProcessNotify(void)
{
  /* USER CODE BEGIN CmdProcessNotify_1 */

  /* USER CODE END CmdProcessNotify_1 */
  UTIL_SEQ_SetTask((1 << CFG_SEQ_Task_Vcom), 0);
  /* USER CODE BEGIN CmdProcessNotify_2 */

  /* USER CODE END CmdProcessNotify_2 */
}

static void OnMacProcessNotify(void)
{
  /* USER CODE BEGIN OnMacProcessNotify_1 */

  /* USER CODE END OnMacProcessNotify_1 */
  UTIL_SEQ_SetTask((1 << CFG_SEQ_Task_LmHandlerProcess), CFG_SEQ_Prio_0);

  /* USER CODE BEGIN OnMacProcessNotify_2 */

  /* USER CODE END OnMacProcessNotify_2 */
}

static void OnTxPeriodicityChanged(uint32_t periodicity)
{
  /* USER CODE BEGIN OnTxPeriodicityChanged_1 */

  /* USER CODE END OnTxPeriodicityChanged_1 */
}

static void OnTxFrameCtrlChanged(LmHandlerMsgTypes_t isTxConfirmed)
{
  /* USER CODE BEGIN OnTxFrameCtrlChanged_1 */

  /* USER CODE END OnTxFrameCtrlChanged_1 */
}

static void OnPingSlotPeriodicityChanged(uint8_t pingSlotPeriodicity)
{
  /* USER CODE BEGIN OnPingSlotPeriodicityChanged_1 */

  /* USER CODE END OnPingSlotPeriodicityChanged_1 */
  LmHandlerParams.PingSlotPeriodicity = pingSlotPeriodicity;
  /* USER CODE BEGIN OnPingSlotPeriodicityChanged_2 */

  /* USER CODE END OnPingSlotPeriodicityChanged_2 */
}

static void OnSystemReset(void)
{
  /* USER CODE BEGIN OnSystemReset_1 */

  /* USER CODE END OnSystemReset_1 */
}

static void OnNvmDataChange(LmHandlerNvmContextStates_t state)
{
  /* USER CODE BEGIN OnNvmDataChange_1 */

  /* USER CODE END OnNvmDataChange_1 */
  AT_event_OnNvmDataChange(state);
  /* USER CODE BEGIN OnNvmDataChange_Last */

  /* USER CODE END OnNvmDataChange_Last */
}

static void OnStoreContextRequest(void *nvm, uint32_t nvm_size)
{
  /* USER CODE BEGIN OnStoreContextRequest_1 */

  /* USER CODE END OnStoreContextRequest_1 */
  AT_event_OnStoreContextRequest(nvm, nvm_size);
  /* USER CODE BEGIN OnStoreContextRequest_Last */

  /* USER CODE END OnStoreContextRequest_Last */
}

static void OnRestoreContextRequest(void *nvm, uint32_t nvm_size)
{
  /* USER CODE BEGIN OnRestoreContextRequest_1 */

  /* USER CODE END OnRestoreContextRequest_1 */
  AT_event_OnRestoreContextRequest(nvm, nvm_size);
  /* USER CODE BEGIN OnRestoreContextRequest_Last */

  /* USER CODE END OnRestoreContextRequest_Last */
}
