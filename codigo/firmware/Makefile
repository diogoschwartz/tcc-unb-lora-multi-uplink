TARGET   = E77-Auto-Sensors
BUILDDIR = build

TOOLCHAIN_BIN = ../../toolchain/arm-gnu-toolchain/bin/
PREFIX   = $(TOOLCHAIN_BIN)arm-none-eabi-
CC       = $(PREFIX)gcc
AS       = $(PREFIX)gcc -x assembler-with-cpp
CP       = $(PREFIX)objcopy
SZ       = $(PREFIX)size

CPU      = -mcpu=cortex-m4
FLOAT    = -mfloat-abi=soft
MCU      = $(CPU) -mthumb $(FLOAT)

C_DEFS = \
  -DUSE_HAL_DRIVER \
  -DSTM32WLE5xx \
  -DCORE_CM4

C_INCLUDES = \
  -ICore/Inc \
  -ILoRaWAN/App \
  -ILoRaWAN/Target \
  -IDrivers/CMSIS/Include \
  -IDrivers/CMSIS/Device/ST/STM32WLxx/Include \
  -IDrivers/STM32WLxx_HAL_Driver/Inc \
  -IDrivers/STM32WLxx_HAL_Driver/Inc/Legacy \
  -IMiddlewares/Third_Party/LoRaWAN/Crypto \
  -IMiddlewares/Third_Party/LoRaWAN/LmHandler \
  -IMiddlewares/Third_Party/LoRaWAN/LmHandler/Packages \
  -IMiddlewares/Third_Party/LoRaWAN/Mac \
  -IMiddlewares/Third_Party/LoRaWAN/Mac/Region \
  -IMiddlewares/Third_Party/LoRaWAN/Utilities \
  -IMiddlewares/Third_Party/SubGHz_Phy \
  -IMiddlewares/Third_Party/SubGHz_Phy/stm32_radio_driver \
  -IUtilities/lpm/tiny_lpm \
  -IUtilities/misc \
  -IUtilities/sequencer \
  -IUtilities/timer \
  -IUtilities/trace/adv_trace

CFLAGS = $(MCU) $(C_DEFS) $(C_INCLUDES) -Wall -fdata-sections -ffunction-sections -g -gdwarf-2 -Os
CFLAGS += -MMD -MP -MF"$(@:%.o=%.d)"

LDSCRIPT = STM32WLE5XX_FLASH.ld
LIBS     = -lc -lm -lnosys
LDFLAGS  = $(MCU) -specs=nano.specs -T$(LDSCRIPT) $(LIBS) -Wl,-Map=$(BUILDDIR)/$(TARGET).map,--cref -Wl,--gc-sections

ASM_SOURCES = Drivers/CMSIS/Device/ST/STM32WLxx/Source/Templates/gcc/startup_stm32wle5xx.s

C_SOURCES = \
Core/Src/adc.c \
Core/Src/adc_if.c \
Core/Src/dma.c \
Core/Src/flash_if.c \
Core/Src/gpio.c \
Core/Src/i2c.c \
Core/Src/main.c \
Core/Src/rtc.c \
Core/Src/sensor_board.c \
Core/Src/stm32_lpm_if.c \
Core/Src/stm32wlxx_hal_msp.c \
Core/Src/stm32wlxx_it.c \
Core/Src/subghz.c \
Core/Src/sys_app.c \
Core/Src/sys_debug.c \
Core/Src/system_stm32wlxx.c \
Core/Src/timer_if.c \
Core/Src/usart.c \
Core/Src/usart_if.c \
LoRaWAN/App/app_lorawan.c \
LoRaWAN/App/lora_app.c \
LoRaWAN/App/lora_at.c \
LoRaWAN/App/lora_command.c \
LoRaWAN/App/lora_info.c \
LoRaWAN/App/test_rf.c \
LoRaWAN/Target/radio_board_if.c \
Utilities/trace/adv_trace/stm32_adv_trace.c \
Utilities/lpm/tiny_lpm/stm32_lpm.c \
Utilities/misc/stm32_mem.c \
Utilities/sequencer/stm32_seq.c \
Utilities/misc/stm32_systime.c \
Utilities/timer/stm32_timer.c \
Utilities/misc/stm32_tiny_sscanf.c \
Utilities/misc/stm32_tiny_vsnprintf.c \
Drivers/STM32WLxx_HAL_Driver/Src/stm32wlxx_hal.c \
Drivers/STM32WLxx_HAL_Driver/Src/stm32wlxx_hal_adc.c \
Drivers/STM32WLxx_HAL_Driver/Src/stm32wlxx_hal_adc_ex.c \
Drivers/STM32WLxx_HAL_Driver/Src/stm32wlxx_hal_cortex.c \
Drivers/STM32WLxx_HAL_Driver/Src/stm32wlxx_hal_dma.c \
Drivers/STM32WLxx_HAL_Driver/Src/stm32wlxx_hal_dma_ex.c \
Drivers/STM32WLxx_HAL_Driver/Src/stm32wlxx_hal_exti.c \
Drivers/STM32WLxx_HAL_Driver/Src/stm32wlxx_hal_flash.c \
Drivers/STM32WLxx_HAL_Driver/Src/stm32wlxx_hal_flash_ex.c \
Drivers/STM32WLxx_HAL_Driver/Src/stm32wlxx_hal_gpio.c \
Drivers/STM32WLxx_HAL_Driver/Src/stm32wlxx_hal_i2c.c \
Drivers/STM32WLxx_HAL_Driver/Src/stm32wlxx_hal_i2c_ex.c \
Drivers/STM32WLxx_HAL_Driver/Src/stm32wlxx_hal_pwr.c \
Drivers/STM32WLxx_HAL_Driver/Src/stm32wlxx_hal_pwr_ex.c \
Drivers/STM32WLxx_HAL_Driver/Src/stm32wlxx_hal_rcc.c \
Drivers/STM32WLxx_HAL_Driver/Src/stm32wlxx_hal_rcc_ex.c \
Drivers/STM32WLxx_HAL_Driver/Src/stm32wlxx_hal_rtc.c \
Drivers/STM32WLxx_HAL_Driver/Src/stm32wlxx_hal_rtc_ex.c \
Drivers/STM32WLxx_HAL_Driver/Src/stm32wlxx_hal_subghz.c \
Drivers/STM32WLxx_HAL_Driver/Src/stm32wlxx_hal_tim.c \
Drivers/STM32WLxx_HAL_Driver/Src/stm32wlxx_hal_tim_ex.c \
Drivers/STM32WLxx_HAL_Driver/Src/stm32wlxx_hal_uart.c \
Drivers/STM32WLxx_HAL_Driver/Src/stm32wlxx_hal_uart_ex.c \
Drivers/STM32WLxx_HAL_Driver/Src/stm32wlxx_ll_adc.c \
Middlewares/Third_Party/LoRaWAN/LmHandler/LmHandler.c \
Middlewares/Third_Party/LoRaWAN/LmHandler/Packages/LmhpCompliance.c \
Middlewares/Third_Party/LoRaWAN/LmHandler/Packages/LmhpPackagesRegistration.c \
Middlewares/Third_Party/LoRaWAN/Mac/LoRaMac.c \
Middlewares/Third_Party/LoRaWAN/Mac/LoRaMacAdr.c \
Middlewares/Third_Party/LoRaWAN/Mac/LoRaMacClassB.c \
Middlewares/Third_Party/LoRaWAN/Mac/LoRaMacCommands.c \
Middlewares/Third_Party/LoRaWAN/Mac/LoRaMacConfirmQueue.c \
Middlewares/Third_Party/LoRaWAN/Mac/LoRaMacCrypto.c \
Middlewares/Third_Party/LoRaWAN/Mac/LoRaMacParser.c \
Middlewares/Third_Party/LoRaWAN/Mac/LoRaMacSerializer.c \
Middlewares/Third_Party/LoRaWAN/LmHandler/NvmDataMgmt.c \
Middlewares/Third_Party/LoRaWAN/Mac/Region/Region.c \
Middlewares/Third_Party/LoRaWAN/Mac/Region/RegionEU868.c \
Middlewares/Third_Party/LoRaWAN/Mac/Region/RegionCommon.c \
Middlewares/Third_Party/LoRaWAN/Crypto/cmac.c \
Middlewares/Third_Party/LoRaWAN/Crypto/lorawan_aes.c \
Middlewares/Third_Party/LoRaWAN/Crypto/soft-se.c \
Middlewares/Third_Party/LoRaWAN/Utilities/utilities.c \
Middlewares/Third_Party/SubGHz_Phy/stm32_radio_driver/radio.c \
Middlewares/Third_Party/SubGHz_Phy/stm32_radio_driver/radio_driver.c \
Middlewares/Third_Party/SubGHz_Phy/stm32_radio_driver/radio_fw.c

OBJECTS = $(addprefix $(BUILDDIR)/,$(notdir $(C_SOURCES:.c=.o)))
OBJECTS += $(addprefix $(BUILDDIR)/,$(notdir $(ASM_SOURCES:.s=.o)))
vpath %.c $(sort $(dir $(C_SOURCES)))
vpath %.s $(sort $(dir $(ASM_SOURCES)))

all: $(BUILDDIR)/$(TARGET).elf $(BUILDDIR)/$(TARGET).hex $(BUILDDIR)/$(TARGET).bin

$(BUILDDIR)/%.o: %.c Makefile | $(BUILDDIR)
	$(CC) -c $(CFLAGS) $< -o $@

$(BUILDDIR)/%.o: %.s Makefile | $(BUILDDIR)
	$(AS) -c $(CFLAGS) $< -o $@

$(BUILDDIR)/$(TARGET).elf: $(OBJECTS) Makefile
	$(CC) $(OBJECTS) $(LDFLAGS) -o $@
	$(SZ) $@

$(BUILDDIR)/%.hex: $(BUILDDIR)/%.elf
	$(CP) -O ihex $< $@

$(BUILDDIR)/%.bin: $(BUILDDIR)/%.elf
	$(CP) -O binary -S $< $@

$(BUILDDIR):
	mkdir -p $@

clean:
	rm -rf $(BUILDDIR)

.PHONY: all clean
-include $(wildcard $(BUILDDIR)/*.d)
