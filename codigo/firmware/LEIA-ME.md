# Firmware do terminal

Fontes disponíveis do terminal E77-900M22S (STM32WLE5CCU6), identificados pelo
histórico original como commit `fb0753d447149d2f1badfbf1b672109570faf625`
(08/10/2026). Base indicada no Makefile: STM32CubeWL v1.4.0.

Esta pasta contém 10 arquivos de fonte/cabeçalho e o Makefile. O material recebido
é parcial: faltam, entre outros, `main.c`, `i2c.h`, os drivers HAL/CMSIS,
o startup, o linker script e módulos LoRaWAN exigidos pelo Makefile. Para gerar
o binário, é preciso recompor o projeto original com essas dependências e
configurar `TOOLCHAIN_BIN` para o compilador ARM GNU. A compilação completa
não foi validada nesta revisão.

O firmware usa duty cycle desativado para os ensaios cabeados. Para operação
real, a opção de compilação indicada no fonte é
`-DEXPERIMENT_DUTY_CYCLE_ENABLED=1`.

Os comentários foram retirados; ficaram os avisos de licença e os marcadores `USER CODE`.
