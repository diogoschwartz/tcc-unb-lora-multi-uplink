/******************************************************************************
  * @file    subghz_phy_version.h
  * @author  MCD Application Team
  * @brief   defines the radio driver version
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

#ifndef __SUBGHZ_PHY_VERSION_H__
#define __SUBGHZ_PHY_VERSION_H__

#ifdef __cplusplus
 extern "C" {
#endif

#define SUBGHZ_PHY_VERSION_MAIN   (0x01U)
#define SUBGHZ_PHY_VERSION_SUB1   (0x03U)
#define SUBGHZ_PHY_VERSION_SUB2   (0x01U)
#define SUBGHZ_PHY_TYPE           (0x01U)
#define SUBGHZ_PHY_VERSION        ((SUBGHZ_PHY_VERSION_MAIN  << 24) \
                                   |(SUBGHZ_PHY_VERSION_SUB1 << 16) \
                                   |(SUBGHZ_PHY_VERSION_SUB2 << 8)  \
                                   |(SUBGHZ_PHY_TYPE))

#ifdef __cplusplus
}
#endif

#endif
