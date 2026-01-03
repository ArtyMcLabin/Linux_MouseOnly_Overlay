#!/bin/bash
# TV Overlay (Scratch) - Installation Script

echo "=== TV Overlay (Scratch) Installation ==="

# Install system dependencies
echo "Installing system dependencies..."
sudo apt update
sudo apt install -y python3-gi python3-gi-cairo gir1.2-gtk-3.0 xdotool python3-pip

# Install pynput (required for mouse monitoring)
echo "Installing pynput..."
pip3 install --user pynput

# Create directories
mkdir -p ~/.local/bin
mkdir -p ~/.config/tv-overlay-scratch

# Copy script
cp tv-overlay.py ~/.local/bin/tv-overlay-scratch.py
chmod +x ~/.local/bin/tv-overlay-scratch.py

echo ""
echo "=== Installation complete ==="
echo "Run with: python3 ~/.local/bin/tv-overlay-scratch.py"
echo "Config at: ~/.config/tv-overlay-scratch/config.json"
