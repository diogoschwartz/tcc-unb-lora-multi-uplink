/**
  ******************************************************************************
  * @file    lorawan_version.h
  * @author  MCD Application Team
  * @brief   Identifies the version of LoRaWAN
  ******************************************************************************
  * @attention
  *
  * Copyright (c) 2020(-2021) STMicroelectronics.
  * All rights reserved.
  *
  * This software is licensed under terms that can be found in the LICENSE file
  * in the root directory of this software component.
  * If no LICENSE file comes with this software, it is provided AS-IS.
  *
  ******************************************************************************
  */

#ifndef __LORAWAN_VERSION_H__
#define __LORAWAN_VERSION_H__

#ifdef __cplusplus
extern "C" {
#endif

#define LORAWAN_VERSION_MAIN   (0x02U)
#define LORAWAN_VERSION_SUB1   (0x06U)
#define LORAWAN_VERSION_SUB2   (0x02U)
#define LORAWAN_VERSION_RC     (0x00U)

#define LORAWAN_MAIN_SHIFT     24
#define LORAWAN_SUB1_SHIFT     16
#define LORAWAN_SUB2_SHIFT     8
#define LORAWAN_RC_SHIFT       0

#define LORAWAN_VERSION        ((LORAWAN_VERSION_MAIN  << LORAWAN_MAIN_SHIFT)\
                                |(LORAWAN_VERSION_SUB1 << LORAWAN_SUB1_SHIFT)\
                                |(LORAWAN_VERSION_SUB2 << LORAWAN_SUB2_SHIFT)\
                                |(LORAWAN_VERSION_RC   << LORAWAN_RC_SHIFT))

#ifdef __cplusplus
}
#endif

#endif
