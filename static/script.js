// ───────────────────────────────
// Dashboard JavaScript
// ───────────────────────────────

let lastThreatCount = 0;
let alertSound = null;

// Initialize dashboard
document.addEventListener('DOMContentLoaded', function() {
    initializeDashboard();
    startUpdates();
});

function initializeDashboard() {
    // Get alert sound element
    alertSound = document.getElementById('alertSound');
    
    // Update system time
    updateSystemTime();
    setInterval(updateSystemTime, 1000);
    
    console.log('✅ Dashboard initialized');
}

// ───────────────────────────────
// Update System Time
// ───────────────────────────────
function updateSystemTime() {
    const now = new Date();
    const timeString = now.toLocaleString('en-US', {
        weekday: 'short',
        year: 'numeric',
        month: 'short',
        day: 'numeric',
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit'
    });
    
    document.getElementById('systemTime').textContent = timeString;
}

// ───────────────────────────────
// Start All Updates
// ───────────────────────────────
function startUpdates() {
    // Update detection data every 500ms
    updateDetections();
    setInterval(updateDetections, 500);
    
    // Update sensor data every 1 second
    updateSensors();
    setInterval(updateSensors, 1000);
    
    // Update system status every 2 seconds
    updateSystemStatus();
    setInterval(updateSystemStatus, 2000);
}

// ───────────────────────────────
// Update Detection Data
// ───────────────────────────────
async function updateDetections() {
    try {
        const response = await fetch('/api/detections');
        const data = await response.json();
        
        // Update threat count
        const totalThreats = data.total_threats || 0;
        const threatIndicator = document.getElementById('threatIndicator');
        const threatCountElement = threatIndicator.querySelector('.threat-count');
        
        threatCountElement.textContent = totalThreats;
        
        if (totalThreats > 0) {
            threatIndicator.classList.add('has-threat');
            
            // Play alert sound if new threats detected
            if (totalThreats > lastThreatCount) {
                playAlertSound();
            }
        } else {
            threatIndicator.classList.remove('has-threat');
        }
        
        lastThreatCount = totalThreats;
        
        // Update camera counts
        const cam1Count = data.cam1_detections ? data.cam1_detections.length : 0;
        const cam2Count = data.cam2_detections ? data.cam2_detections.length : 0;
        
        document.getElementById('cam1Count').textContent = cam1Count;
        document.getElementById('cam2Count').textContent = cam2Count;
        
        // Update alerts panel
        updateAlertsPanel(data);
        
    } catch (error) {
        console.error('Error updating detections:', error);
    }
}

// ───────────────────────────────
// Update Alerts Panel
// ───────────────────────────────
function updateAlertsPanel(data) {
    const alertsContainer = document.getElementById('alertsContainer');
    const allDetections = [
        ...(data.cam1_detections || []),
        ...(data.cam2_detections || [])
    ];
    
    if (allDetections.length === 0) {
        alertsContainer.innerHTML = `
            <div class="no-alerts">
                <i class="fas fa-check-circle"></i>
                <p>No threats detected</p>
            </div>
        `;
        return;
    }
    
    // Sort by confidence (highest first)
    allDetections.sort((a, b) => b.confidence - a.confidence);
    
    // Take only the top 5 most recent/confident detections
    const topDetections = allDetections.slice(0, 5);
    
    let html = '';
    topDetections.forEach(detection => {
        const time = new Date().toLocaleTimeString();
        const confidence = (detection.confidence * 100).toFixed(0);
        const threatLevel = getThreatLevel(detection.confidence);
        
        html += `
            <div class="alert-item">
                <div class="alert-content">
                    <div class="alert-title">
                        🚨 ${detection.class} Detected - Camera ${detection.camera}
                    </div>
                    <div class="alert-details">
                        Confidence: ${confidence}% | Threat Level: ${threatLevel}
                    </div>
                </div>
                <div class="alert-time">${time}</div>
            </div>
        `;
    });
    
    alertsContainer.innerHTML = html;
}

function getThreatLevel(confidence) {
    if (confidence >= 0.8) return 'HIGH';
    if (confidence >= 0.65) return 'MEDIUM';
    return 'LOW';
}

// ───────────────────────────────
// Update Sensor Data
// ───────────────────────────────
async function updateSensors() {
    try {
        const response = await fetch('/api/sensors');
        const data = await response.json();
        
        if (data.error) {
            console.warn('Sensor error:', data.error);
            return;
        }
        
        const sensorsGrid = document.getElementById('sensorsGrid');
        let html = '';
        
        // Create sensor cards for all configured sensors
        for (const [sensorId, sensor] of Object.entries(data)) {
            const statusClass = sensor.status === 'active' ? 'active' : 'disconnected';
            const alertClass = sensor.alert ? 'alert' : '';
            const value = sensor.status === 'active' ? 
                (typeof sensor.value === 'number' ? sensor.value.toFixed(1) : sensor.value) : 
                '--';
            
            html += `
                <div class="sensor-card ${statusClass} ${alertClass}">
                    <div class="sensor-header">
                        <span class="sensor-icon">${sensor.icon}</span>
                        <span class="sensor-status ${statusClass}">
                            ${sensor.status}
                        </span>
                    </div>
                    <div class="sensor-name">${sensor.name}</div>
                    <div class="sensor-reading">
                        <span class="sensor-value">${value}</span>
                        <span class="sensor-unit">${sensor.unit}</span>
                    </div>
                </div>
            `;
        }
        
        sensorsGrid.innerHTML = html;
        
    } catch (error) {
        console.error('Error updating sensors:', error);
    }
}

// ───────────────────────────────
// Update System Status
// ───────────────────────────────
async function updateSystemStatus() {
    try {
        const response = await fetch('/api/system_status');
        const data = await response.json();
        
        // Update CPU
        const cpuPercent = data.cpu_percent || 0;
        document.getElementById('cpuProgress').style.width = cpuPercent + '%';
        document.getElementById('cpuValue').textContent = cpuPercent.toFixed(1) + '%';
        
        // Color coding for CPU
        const cpuProgress = document.getElementById('cpuProgress');
        if (cpuPercent > 80) {
            cpuProgress.style.background = 'linear-gradient(90deg, #ef4444, #dc2626)';
        } else if (cpuPercent > 60) {
            cpuProgress.style.background = 'linear-gradient(90deg, #f59e0b, #d97706)';
        } else {
            cpuProgress.style.background = 'linear-gradient(90deg, #2563eb, #1e40af)';
        }
        
        // Update Memory
        const memoryPercent = data.memory_percent || 0;
        document.getElementById('memoryProgress').style.width = memoryPercent + '%';
        document.getElementById('memoryValue').textContent = memoryPercent.toFixed(1) + '%';
        
        // Color coding for Memory
        const memoryProgress = document.getElementById('memoryProgress');
        if (memoryPercent > 80) {
            memoryProgress.style.background = 'linear-gradient(90deg, #ef4444, #dc2626)';
        } else if (memoryPercent > 60) {
            memoryProgress.style.background = 'linear-gradient(90deg, #f59e0b, #d97706)';
        } else {
            memoryProgress.style.background = 'linear-gradient(90deg, #2563eb, #1e40af)';
        }
        
        // Update Temperature
        const temp = data.temperature || 0;
        document.getElementById('tempValue').textContent = temp.toFixed(1) + '°C';
        
        // Update Uptime
        const uptime = data.uptime || 0;
        document.getElementById('uptimeValue').textContent = formatUptime(uptime);
        
    } catch (error) {
        console.error('Error updating system status:', error);
    }
}

// ───────────────────────────────
// Helper Functions
// ───────────────────────────────
function formatUptime(seconds) {
    const days = Math.floor(seconds / 86400);
    const hours = Math.floor((seconds % 86400) / 3600);
    const minutes = Math.floor((seconds % 3600) / 60);
    const secs = Math.floor(seconds % 60);
    
    if (days > 0) {
        return `${days}d ${hours}h ${minutes}m`;
    } else if (hours > 0) {
        return `${hours}h ${minutes}m ${secs}s`;
    } else if (minutes > 0) {
        return `${minutes}m ${secs}s`;
    } else {
        return `${secs}s`;
    }
}

function playAlertSound() {
    if (alertSound) {
        alertSound.currentTime = 0;
        alertSound.play().catch(err => {
            // Ignore autoplay errors (browser policy)
            console.log('Alert sound blocked by browser');
        });
    }
}

// ───────────────────────────────
// Error Handling
// ───────────────────────────────
window.addEventListener('error', function(e) {
    console.error('Dashboard error:', e.error);
});

// Check video feed status
document.getElementById('videoFeed').addEventListener('error', function() {
    console.error('Video feed error - check camera connection');
    this.style.opacity = '0.5';
});

document.getElementById('videoFeed').addEventListener('load', function() {
    this.style.opacity = '1';
});

console.log('🚀 Dashboard script loaded');
