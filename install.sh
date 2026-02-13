#!/bin/bash
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Security & Monitoring Dashboard - Installation Script
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

set -e  # Exit on error

echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "🛡️  Security & Monitoring Dashboard Installation"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo ""

# Check if running on Raspberry Pi
if [ -f /proc/device-tree/model ]; then
    MODEL=$(cat /proc/device-tree/model)
    echo "✅ Detected: $MODEL"
else
    echo "⚠️  Not running on Raspberry Pi, continuing anyway..."
fi
echo ""

# Update system
echo "📦 Updating system packages..."
sudo apt update
sudo apt upgrade -y
echo ""

# Install system dependencies
echo "📦 Installing system dependencies..."
sudo apt install -y \
    python3-pip \
    python3-opencv \
    python3-serial \
    libatlas-base-dev \
    libhdf5-dev \
    libhdf5-serial-dev \
    libharfbuzz0b \
    libwebp7 \
    libtiff5 \
    libjasper-dev \
    libilmbase25 \
    libopenexr25 \
    libgstreamer1.0-0 \
    libavcodec58 \
    libavformat58 \
    libswscale5
echo ""

# Install Python packages
echo "📦 Installing Python dependencies..."
pip3 install --upgrade pip
pip3 install -r requirements.txt
echo ""

# Setup user permissions
echo "🔐 Setting up user permissions..."
sudo usermod -a -G video $USER
sudo usermod -a -G dialout $USER
echo "⚠️  You may need to log out and log back in for permissions to take effect"
echo ""

# Create necessary directories
echo "📁 Creating directories..."
mkdir -p Normal_Compressed/weights
echo ""

# Check for YOLO model
echo "🔍 Checking for YOLO model..."
if [ ! -f "Normal_Compressed/weights/best.pt" ]; then
    echo "⚠️  YOLO model not found at Normal_Compressed/weights/best.pt"
    echo "   Please place your trained model at this location before running."
else
    echo "✅ YOLO model found"
fi
echo ""

# Check for cameras
echo "📹 Checking for cameras..."
if ls /dev/video* 1> /dev/null 2>&1; then
    echo "✅ Found cameras:"
    ls -l /dev/video*
else
    echo "⚠️  No cameras detected. Please connect USB cameras."
fi
echo ""

# Check for Arduino/Seeeduino
echo "🔌 Checking for Seeeduino/Arduino..."
if ls /dev/ttyUSB* 1> /dev/null 2>&1 || ls /dev/ttyACM* 1> /dev/null 2>&1; then
    echo "✅ Found serial devices:"
    ls -l /dev/ttyUSB* /dev/ttyACM* 2>/dev/null || true
else
    echo "⚠️  No serial devices detected. Please connect Seeeduino."
fi
echo ""

# Create systemd service (optional)
read -p "🤔 Do you want to install as a system service (auto-start on boot)? (y/n): " -n 1 -r
echo
if [[ $REPLY =~ ^[Yy]$ ]]; then
    echo "📝 Creating systemd service..."
    
    SERVICE_FILE="/etc/systemd/system/security-dashboard.service"
    SCRIPT_DIR=$(pwd)
    
    sudo tee $SERVICE_FILE > /dev/null <<EOF
[Unit]
Description=Security & Monitoring Dashboard
After=network.target

[Service]
Type=simple
User=$USER
WorkingDirectory=$SCRIPT_DIR
ExecStart=/usr/bin/python3 $SCRIPT_DIR/main.py
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
EOF
    
    sudo systemctl daemon-reload
    sudo systemctl enable security-dashboard.service
    
    echo "✅ System service created and enabled"
    echo "   Start with: sudo systemctl start security-dashboard"
    echo "   Stop with:  sudo systemctl stop security-dashboard"
    echo "   Status:     sudo systemctl status security-dashboard"
fi
echo ""

# Get IP address
IP_ADDR=$(hostname -I | awk '{print $1}')

echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "✅ Installation Complete!"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo ""
echo "📋 Next Steps:"
echo ""
echo "1. Upload seeeduino_sensors.ino to your Arduino/Seeeduino"
echo "   - Open Arduino IDE"
echo "   - Select your board and port"
echo "   - Upload the sketch"
echo ""
echo "2. Place your YOLO model at:"
echo "   Normal_Compressed/weights/best.pt"
echo ""
echo "3. Start the system:"
echo "   python3 main.py"
echo ""
echo "4. Access the dashboard:"
echo "   Local:  http://localhost:5000"
echo "   Remote: http://$IP_ADDR:5000"
echo ""
echo "📖 For more information, see README.md"
echo ""
echo "🎉 Happy monitoring!"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
