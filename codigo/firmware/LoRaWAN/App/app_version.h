/* USER CODE BEGIN Header */
/**
  ******************************************************************************
  * @file    app_version.h
  * @author  MCD Application Team
  * @brief   Definition the version of the application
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

#ifndef __APP_VERSION_H__
#define __APP_VERSION_H__

#ifdef __cplusplus
extern "C" {
#endif

/* USER CODE BEGIN Includes */

/* USER CODE END Includes */

/* USER CODE BEGIN ET */

/* USER CODE END ET */

#define APP_VERSION_MAIN   (0x01U)
#define APP_VERSION_SUB1   (0x04U)
#define APP_VERSION_SUB2   (0x00U)
#define APP_VERSION_RC     (0x00U)

#define APP_VERSION_MAIN_SHIFT 24
#define APP_VERSION_SUB1_SHIFT 16
#define APP_VERSION_SUB2_SHIFT 8
#define APP_VERSION_RC_SHIFT   0

/* USER CODE BEGIN EC */

/* USER CODE END EC */

/* USER CODE BEGIN EV */

/* USER CODE END EV */

#define APP_VERSION         ((APP_VERSION_MAIN  << APP_VERSION_MAIN_SHIFT)\
                             |(APP_VERSION_SUB1 << APP_VERSION_SUB1_SHIFT)\
                             |(APP_VERSION_SUB2 << APP_VERSION_SUB2_SHIFT)\
                             |(APP_VERSION_RC   << APP_VERSION_RC_SHIFT))

/* USER CODE BEGIN EM */

/* USER CODE END EM */

/* USER CODE BEGIN EFP */

/* USER CODE END EFP */

#ifdef __cplusplus
}
#endif

#endif
