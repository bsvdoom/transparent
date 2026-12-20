#!/usr/bin/env bash
echo "STARTING"
#sleep 10
export DISPLAY=:0
cd /home/adam/transparent
screen -dmS transparent /home/adam/transparent/venv/bin/python3 /home/adam/transparent/main.py
