#!/bin/sh

PINCTRL=/usr/bin/pinctrl

SX1302_RESET_PIN=17
SX1302_POWER_EN_PIN=18
SX1261_RESET_PIN=5

set_high() {
    $PINCTRL set "$1" op dh
}

set_low() {
    $PINCTRL set "$1" op dl
}

start() {
    echo "WM1302 power enable GPIO${SX1302_POWER_EN_PIN}"
    set_high "$SX1302_POWER_EN_PIN"
    sleep 0.2

    echo "WM1302 reset pulse: SX1302 GPIO${SX1302_RESET_PIN}, SX1261 GPIO${SX1261_RESET_PIN}"
    set_low "$SX1302_RESET_PIN"
    set_low "$SX1261_RESET_PIN"
    sleep 0.1

    set_high "$SX1302_RESET_PIN"
    set_high "$SX1261_RESET_PIN"
    sleep 0.1

    set_low "$SX1302_RESET_PIN"
    set_low "$SX1261_RESET_PIN"
    sleep 0.2

    echo "WM1302 reset done"
}

stop() {
    echo "WM1302 power disable"
    set_low "$SX1302_POWER_EN_PIN"
}

case "$1" in
    start)
        start
        ;;
    stop)
        stop
        ;;
    *)
        echo "Usage: $0 {start|stop}"
        exit 1
        ;;
esac
