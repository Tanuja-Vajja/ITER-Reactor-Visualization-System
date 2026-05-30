import sys, os, time, math, csv, random
from datetime import datetime

# optional HDF5 support
try:
    import h5py, numpy as np
    HAVE_H5 = True
except Exception:
    HAVE_H5 = False

from PyQt5 import QtWidgets, QtCore, QtGui
from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure

# ---------------- Real-time plot ----------------
class RealTimePlot(FigureCanvas):
    def __init__(self, parent=None, width=6, height=3.2, dpi=100):
        fig = Figure(figsize=(width, height), dpi=dpi, constrained_layout=True)
        self.ax = fig.add_subplot(111)
        super().__init__(fig)
        if parent is not None:
            self.setParent(parent)
        self.xdata = []
        self.ydata = []
        self.line, = self.ax.plot([], [], linewidth=1.4)
        self.ax.set_xlabel("Time (s)")
        self.ax.set_ylabel("Normalized (a.u.)")
        self.ax.grid(True)
        self.start_time = None
        self.frozen = False

    def reset(self):
        self.xdata = []
        self.ydata = []
        self.start_time = time.time()
        self.frozen = False
        self.line.set_data(self.xdata, self.ydata)
        self.ax.relim()
        self.ax.autoscale_view()
        self.draw_idle()

    def freeze(self):
        self.frozen = True

    def update_plot(self, value):
        if self.frozen: 
            return
        if self.start_time is None:
            self.start_time = time.time()
        t = time.time() - self.start_time
        self.xdata.append(t)
        self.ydata.append(value)
        N = 800
        self.xdata = self.xdata[-N:]
        self.ydata = self.ydata[-N:]
        self.line.set_data(self.xdata, self.ydata)
        self.ax.relim()
        self.ax.autoscale_view()
        self.draw_idle()

# ---------------- Plant schematic with animated plasma glow ----------------
class PlantSchematic(QtWidgets.QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(360, 320)
        self.status = {
            "Vacuum (a.u.)": 1.0,
            "Magnet I (kA)": 0.0,
            "Coolant T (K)": 293.0
        }
        self.plasma_on = False
        self.plasma_brightness = 0.0
        self._glow_phase = 0.0
        # animation timer to animate the glow independent of sample timer
        self.anim_timer = QtCore.QTimer(self)
        self.anim_timer.setInterval(80)  # 12.5 Hz visual update
        self.anim_timer.timeout.connect(self._animate_glow)
        self.anim_timer.start()

    def _animate_glow(self):
        # smooth pulsation when plasma_on; decay when off
        if self.plasma_on:
            self._glow_phase += 0.18
            self.plasma_brightness = 0.45 + 0.55 * (0.5 + 0.5 * math.sin(self._glow_phase))
        else:
            # decay to 0
            self._glow_phase += 0.08
            self.plasma_brightness = max(0.0, self.plasma_brightness - 0.03)
        self.update()

    def paintEvent(self, event):
        qp = QtGui.QPainter(self)
        r = self.rect()
        qp.fillRect(r, QtGui.QColor(14, 18, 22))
        center = r.center()
        radius = min(r.width(), r.height()) // 3

        # outer (vacuum vessel)
        pen = QtGui.QPen(QtGui.QColor(80, 200, 180))
        pen.setWidth(6)
        qp.setPen(pen)
        qp.setBrush(QtGui.QBrush(QtGui.QColor(0,0,0,0)))
        qp.drawEllipse(center, radius, radius)

        # inner plasma boundary
        pen.setWidth(3)
        pen.setColor(QtGui.QColor(120, 170, 240))
        qp.setPen(pen)
        qp.drawEllipse(center, int(radius * 0.6), int(radius * 0.6))

        # plasma glow (radial gradient), brightness controlled by plasma_brightness
        if self.plasma_brightness > 0.01:
            grad = QtGui.QRadialGradient(center, radius)
            # use brightness to set alpha
            b = min(1.0, max(0.0, self.plasma_brightness))
            # core color (orange-ish) and faint edges
            grad.setColorAt(0.0, QtGui.QColor(255, 140, 60, int(220 * b)))
            grad.setColorAt(0.45, QtGui.QColor(255, 110, 40, int(120 * b)))
            grad.setColorAt(1.0, QtGui.QColor(0, 0, 0, 0))
            qp.setBrush(QtGui.QBrush(grad))
            qp.setPen(QtGui.QPen(QtCore.Qt.NoPen))
            qp.drawEllipse(center, int(radius * 0.55), int(radius * 0.55))

        # small overlay to indicate interlock
        if getattr(self, "interlock_active", False):
            qp.fillRect(r, QtGui.QColor(120, 10, 10, 40))

        # draw left-side labels
        qp.setPen(QtGui.QPen(QtGui.QColor(220, 220, 220)))
        qp.setFont(QtGui.QFont("Sans", 10))
        x = 12
        qp.drawText(x, 22, f"Vacuum: {self.status.get('Vacuum (a.u.)', 1.0):.3f}")
        qp.drawText(x, 44, f"Magnet I: {self.status.get('Magnet I (kA)', 0.0):.2f} kA")
        qp.drawText(x, 66, f"Coolant T: {self.status.get('Coolant T (K)', 293.0):.1f} K")

# ---------------- Alarm list ----------------
class AlarmList(QtWidgets.QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumWidth(340)
        layout = QtWidgets.QVBoxLayout(self)
        title = QtWidgets.QLabel("Alarms & Events")
        title.setAlignment(QtCore.Qt.AlignCenter)
        title.setStyleSheet("font-weight:700; color:#ffd28a;")
        layout.addWidget(title)
        self.list = QtWidgets.QListWidget()
        self.list.setStyleSheet("background:#07090b; color:#fff;")
        layout.addWidget(self.list, 1)

    def add(self, text, severity="info"):
        ts = datetime.now().strftime("%H:%M:%S")
        item = QtWidgets.QListWidgetItem(f"[{ts}] {text}")
        if severity == "crit":
            item.setBackground(QtGui.QColor(140, 24, 24)); item.setForeground(QtGui.QColor(255,230,230))
        elif severity == "warn":
            item.setBackground(QtGui.QColor(90,70,10)); item.setForeground(QtGui.QColor(255,245,200))
        else:
            item.setBackground(QtGui.QColor(20,40,20)); item.setForeground(QtGui.QColor(220,255,220))
        self.list.insertItem(0, item)
        while self.list.count() > 400:
            self.list.takeItem(self.list.count() - 1)

# ---------------- Control Panel w/ checklist (descriptions) ----------------
class ControlPanel(QtWidgets.QWidget):
    start = QtCore.pyqtSignal()
    stop = QtCore.pyqtSignal()
    abort = QtCore.pyqtSignal()
    prepare = QtCore.pyqtSignal()
    snapshot = QtCore.pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumWidth(360)
        v = QtWidgets.QVBoxLayout(self)

        # pre-shot group with descriptions
        group = QtWidgets.QGroupBox("Pre-shot Checklist (tick to confirm)")
        g_layout = QtWidgets.QGridLayout(group)
        self.chk_vac = QtWidgets.QCheckBox("Vacuum ready")
        self.chk_vac.setToolTip("Chamber pressure stable and within required limit (e.g., <1e-4 Torr).")
        self.chk_mag = QtWidgets.QCheckBox("Magnets charged")
        self.chk_mag.setToolTip("TF / PF coils energised and ready for ramp.")
        self.chk_cool = QtWidgets.QCheckBox("Cooling ready")
        self.chk_cool.setToolTip("Cryogenics and coolant loops nominal, heat removal ready.")
        self.chk_safe = QtWidgets.QCheckBox("Safety interlocks OK")
        self.chk_safe.setToolTip("All critical interlocks are satisfied; no blocking alarms.")
        g_layout.addWidget(self.chk_vac, 0, 0)
        g_layout.addWidget(QtWidgets.QLabel("— chamber pressure stable"), 0, 1)
        g_layout.addWidget(self.chk_mag, 1, 0)
        g_layout.addWidget(QtWidgets.QLabel("— coils pre-charged"), 1, 1)
        g_layout.addWidget(self.chk_cool, 2, 0)
        g_layout.addWidget(QtWidgets.QLabel("— cooling & cryo ready"), 2, 1)
        g_layout.addWidget(self.chk_safe, 3, 0)
        g_layout.addWidget(QtWidgets.QLabel("— no critical alarms"), 3, 1)
        self.prepare_btn = QtWidgets.QPushButton("Prepare Shot")
        self.prepare_btn.clicked.connect(self._prepare_clicked)
        g_layout.addWidget(self.prepare_btn, 4, 0, 1, 2)
        v.addWidget(group)

        # action buttons
        self.btn_start = QtWidgets.QPushButton("Start Pulse")
        self.btn_stop = QtWidgets.QPushButton("Stop Pulse")
        self.btn_abort = QtWidgets.QPushButton("ABORT (EMERGENCY)")
        self.btn_snapshot = QtWidgets.QPushButton("Save Snapshot")
        for b in (self.btn_start, self.btn_stop, self.btn_abort, self.btn_snapshot):
            b.setFixedHeight(40); v.addWidget(b)
        self.btn_start.setEnabled(False)
        self.btn_stop.setEnabled(False)
        self.btn_abort.setEnabled(False)

        self.btn_start.clicked.connect(lambda: self.start.emit())
        self.btn_stop.clicked.connect(lambda: self.stop.emit())
        self.btn_abort.clicked.connect(lambda: self.abort.emit())
        self.btn_snapshot.clicked.connect(lambda: self.snapshot.emit())

    def _prepare_clicked(self):
        ok = self.chk_vac.isChecked() and self.chk_mag.isChecked() and self.chk_cool.isChecked() and self.chk_safe.isChecked()
        if ok:
            QtWidgets.QMessageBox.information(self, "Prepared", "All pre-shot checks are OK. Ready to start.")
            self.btn_start.setEnabled(True)
            self.btn_abort.setEnabled(True)
            self.prepare.emit()
            self.prepare_btn.setEnabled(False)
        else:
            QtWidgets.QMessageBox.warning(self, "Checklist incomplete", "Please complete all checks before preparing the shot.")

    def reset(self):
        self.prepare_btn.setEnabled(True)
        self.btn_start.setEnabled(False)
        self.btn_stop.setEnabled(False)
        self.btn_abort.setEnabled(False)
        for cb in (self.chk_vac, self.chk_mag, self.chk_cool, self.chk_safe):
            cb.setChecked(False)
        # ---------------- Parameter thresholds ----------------
        self.THRESH = {
            "Magnet I (kA)":        {"warn_high": 60,  "crit_high": 70},
            "PF1 current (kA)":     {"warn_high": 18,  "crit_high": 20},
            "Toroidal B (T)":       {"warn_high": 5.5, "crit_high": 6.0},
            "Vacuum (a.u.)":        {"crit_low": 0.07, "warn_low": 0.15},

            "Beam Power (MW)":      {"warn_high": 45,  "crit_high": 55},
            "RF Power (MW)":        {"warn_high": 50,  "crit_high": 60},
            "Total Power (MW)":     {"warn_high": 80,  "crit_high": 90},
            "Input Power (MW)":     {"warn_high": 280, "crit_high": 300},

            "Plasma I (kA)":        {"warn_high": 60,  "crit_high": 70},
            "Plasma density (10^19/m3)": {"warn_high": 6, "crit_high": 8},

            "Neutron rate (10^6/s)": {"warn_high": 12, "crit_high": 15},
            "Fusion Power (MW)":     {"warn_high": 15, "crit_high": 20},

            "Coolant T (K)":         {"warn_high": 310, "crit_high": 315},
            "Divertor T (K)":        {"warn_high": 550, "crit_high": 600},
            "Cryostat T (K)":        {"warn_high": 4.4, "crit_high": 4.6},

            "Fuel inj (sccm)":       {"warn_high": 14,  "crit_high": 16}
        }

# ---------------- Main GUI ----------------
class IterGuiSim(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("ITER-like GUI Simulator — Final")
        self.resize(1400, 820)
        os.makedirs("shots", exist_ok=True)

        # central layout
        central = QtWidgets.QWidget()
        self.setCentralWidget(central)
        hl = QtWidgets.QHBoxLayout(central)
        hl.setSpacing(8); hl.setContentsMargins(8,8,8,8)

        # left plant schematic
        self.plant = PlantSchematic()
        left_frame = QtWidgets.QFrame(); left_frame.setFrameShape(QtWidgets.QFrame.StyledPanel)
        left_layout = QtWidgets.QVBoxLayout(left_frame)
        left_layout.addWidget(self.plant)
        hl.addWidget(left_frame, 2)

        # center trends + telemetry
        center = QtWidgets.QFrame(); center.setFrameShape(QtWidgets.QFrame.StyledPanel)
        cl = QtWidgets.QVBoxLayout(center)
        header = QtWidgets.QHBoxLayout()
        title = QtWidgets.QLabel("Real-time Trends & Telemetry")
        title.setStyleSheet("font-weight:700; font-size:16px;")
        header.addWidget(title); header.addStretch(1)
        self.status_lbl = QtWidgets.QLabel("Status: IDLE")
        header.addWidget(self.status_lbl)
        cl.addLayout(header)

        self.plot = RealTimePlot(self, width=9, height=4.5)
        cl.addWidget(self.plot, 5)

        # telemetry grid with 16 parameters (4 columns x 4 rows)
        tele = QtWidgets.QWidget(); tgrid = QtWidgets.QGridLayout(tele); tgrid.setSpacing(8)
        self.param_names = [
            "Magnet I (kA)", "PF1 current (kA)", "Toroidal B (T)", "Vacuum (a.u.)",
            "Beam Power (MW)", "RF Power (MW)", "Total Power (MW)", "Input Power (MW)",
            "Plasma I (kA)", "Plasma density (10^19/m3)", "Neutron rate (10^6/s)", "Fusion Power (MW)",
            "Coolant T (K)", "Divertor T (K)", "Cryostat T (K)", "Fuel inj (sccm)"
        ]
        self.param_widgets = {}
        for i, name in enumerate(self.param_names):
            lbl = QtWidgets.QLabel(name)
            val = QtWidgets.QLabel("----")
            val.setFont(QtGui.QFont("Monospace", 11)); val.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
            val.setStyleSheet("background:#0f1720; padding:6px; border-radius:6px;")
            row = i // 4; col = (i % 4) * 2
            tgrid.addWidget(lbl, row, col)
            tgrid.addWidget(val, row, col + 1)
            self.param_widgets[name] = val
        cl.addWidget(tele, 2)
        hl.addWidget(center, 5)

        # right alarms + control
        right = QtWidgets.QFrame(); right.setFrameShape(QtWidgets.QFrame.StyledPanel)
        rl = QtWidgets.QVBoxLayout(right)
        self.alarms = AlarmList()
        rl.addWidget(self.alarms, 6)
        self.controls = ControlPanel()
        rl.addWidget(self.controls, 4)
        hl.addWidget(right, 3)

        # status bar
        self.statusBar().showMessage("Ready — complete Pre-shot checklist to prepare a shot")

        # simulation state
        self.running = False
        self.frozen = False
        self.sim_start = None
        self.rate_hz = 5.0
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(int(1000 / self.rate_hz))
        self.timer.timeout.connect(self._simulate_step)
        self.timer.start()
        self.record_buffer = []
        self.pulse_number = self._next_pulse_num()
        self.current_meta = {}

        # connect controls
        self.controls.start.connect(self._start_pulse)
        self.controls.stop.connect(self._stop_pulse)
        self.controls.abort.connect(self._abort_pulse)
        self.controls.prepare.connect(self._on_prepare)
        self.controls.snapshot.connect(self._save_snapshot)

        # style
        self.setStyleSheet("""
            QMainWindow { background: #09121a; color: #e6eef3; }
            QLabel { color: #d6e6ef; }
            QFrame { background: #071018; border-radius:6px; }
            QPushButton { background: #23784f; color: white; border-radius:8px; padding:6px; }
            QPushButton:disabled { background: #3c4850; color: #9aa6ad; }
        """)
        # initialize idle display
        self._apply_values(self._simulate_values(False, 0.0))

    def _next_pulse_num(self):
        try:
            files = os.listdir("shots")
            cnt = sum(1 for f in files if f.startswith("shot_") and f.endswith(".csv"))
            return cnt + 1
        except Exception:
            return 1

    # ---------------- State handlers ----------------
    def _on_prepare(self):
        self.statusBar().showMessage("Prepared. Ready to start.")
        self.status_lbl.setText("Status: PREPARED")

    def _start_pulse(self):
        # pre-start interlocks check using current UI values:
        if self._prestart_interlock():
            QtWidgets.QMessageBox.critical(self, "Interlock", "Pre-start interlock active — cannot start.")
            return
        self.running = True
        self.frozen = False
        self.sim_start = time.time()
        self.plot.reset()
        self.record_buffer = []
        self.current_meta = {"pulse_number": self.pulse_number, "started_at": datetime.now().isoformat(), "aborted": False, "abort_reason": None}
        self.plant.plasma_on = True
        self.plant.interlock_active = False
        self.controls.btn_start.setEnabled(False)
        self.controls.btn_stop.setEnabled(True)
        self.controls.btn_abort.setEnabled(True)
        self.controls.btn_snapshot.setEnabled(False)
        self.statusBar().showMessage(f"Pulse #{self.pulse_number} running — recording")
        self.status_lbl.setText("Status: RUNNING")
        self.alarms.add(f"Pulse #{self.pulse_number} started", "info")

    def _stop_pulse(self):
        if not self.running:
            return
        self.running = False
        self.frozen = True
        self.plot.freeze()
        self.plant.plasma_on = False
        self.controls.btn_start.setEnabled(False)
        self.controls.btn_stop.setEnabled(False)
        self.controls.btn_abort.setEnabled(False)
        self.controls.btn_snapshot.setEnabled(True)
        self.current_meta["ended_at"] = datetime.now().isoformat()
        self.current_meta["aborted"] = False
        self.alarms.add(f"Pulse #{self.pulse_number} stopped", "info")
        self.status_lbl.setText("Status: IDLE (shot ended)")
        self.statusBar().showMessage("Pulse ended — saving shot...")
        self._save_shot(auto=True)
        self.pulse_number += 1
        self.controls.reset()

    def _abort_pulse(self):
        if not self.running:
            self.alarms.add("Abort pressed while not running", "warn")
            return
        # immediate abort
        self.running = False
        self.frozen = True
        self.plot.freeze()
        self.plant.plasma_on = False
        self.controls.btn_start.setEnabled(False)
        self.controls.btn_stop.setEnabled(False)
        self.controls.btn_abort.setEnabled(False)
        self.controls.btn_snapshot.setEnabled(True)
        self.current_meta["ended_at"] = datetime.now().isoformat()
        self.current_meta["aborted"] = True
        self.current_meta["abort_reason"] = "Operator ABORT"
        self.alarms.add(f"Pulse #{self.pulse_number} ABORTED by operator!", "crit")
        self.status_lbl.setText("Status: ABORTED")
        self.statusBar().showMessage("Abort — saving shot with abort flag")
        self._save_shot(auto=True)
        self.pulse_number += 1
        self.controls.reset()

    # ---------------- Interlocks ----------------
    def _prestart_interlock(self):
        # read displayed values (if placeholders present, assume OK)
        vac = float(self.param_widgets["Vacuum (a.u.)"].text() if self.param_widgets["Vacuum (a.u.)"].text() != "----" else 1.0)
        coolant = float(self.param_widgets["Coolant T (K)"].text() if self.param_widgets["Coolant T (K)"].text() != "----" else 293.0)
        if vac < 0.05:
            self.alarms.add("Pre-start interlock: Vacuum below safe limit", "crit")
            return True
        if coolant > 320.0:
            self.alarms.add("Pre-start interlock: Coolant too hot", "crit")
            return True
        return False

    def _runtime_interlock(self, vals):
        # return (bool, reason)
        if vals["Vacuum (a.u.)"] < 0.07:
            return True, "Vacuum degraded <0.07"
        if vals["Coolant T (K)"] > 315.0:
            return True, "Coolant temperature >315 K"
        if vals["Magnet I (kA)"] > 68.0:
            return True, "Magnet current >68 kA"
        if vals["Input Power (MW)"] > 300.0:
            return True, "Input power exceeded safety (300 MW)"
        return False, None

    # ---------------- Simulation of values ----------------
    def _simulate_values(self, running, t):
        # realistic-like ranges; running -> ramp; idle -> small noise
        if running:
            plasma_i = min(70.0, max(0.0, t * 6.2 + random.uniform(-1.0, 1.0)))
            magnet_i = min(70.0, plasma_i * (0.96 + random.uniform(-0.015, 0.015)))
            pf1 = min(20.0, plasma_i * 0.17 + random.uniform(-0.6, 0.6))
            tor_b = min(6.0, 2.5 + plasma_i * 0.02 + random.uniform(-0.03, 0.03))
            beam = min(50.0, t * 1.22 + random.uniform(-2.0, 2.0))
            rf = max(0.0, min(60.0, beam * (0.15 + random.uniform(-0.05, 0.05)) + random.uniform(0.0, 5.0)))
            total_power = round(beam + rf, 2)
            # Input power from grid (magnets + heating + auxiliaries). simulate larger numbers.
            input_power = round(120.0 + plasma_i * 1.1 + random.uniform(-8, 8), 2)  # MW
            vacuum = max(0.01, 1.0 - t * 0.002 + random.uniform(-0.02, 0.02))
            coolant = 293.0 + t * 0.01 + random.uniform(-0.3, 0.3)
            neutron = max(0.0, plasma_i * 0.13 + random.uniform(-0.8, 0.8))
            density = max(0.3, 2.0 + plasma_i * 0.02 + random.uniform(-0.15, 0.15))
            divertor = 300.0 + plasma_i * 0.65 + random.uniform(-3.0, 3.0)
            cryo = 4.2 + random.uniform(-0.02, 0.02)
            fuel = 5.0 + plasma_i * 0.09 + random.uniform(-0.4, 0.4)
            fusion_power = max(0.0, (neutron * 0.2) + random.uniform(-0.5, 0.5))  # arbitrary scale
            return {
                "Magnet I (kA)": round(magnet_i, 2),
                "PF1 current (kA)": round(pf1, 2),
                "Toroidal B (T)": round(tor_b, 3),
                "Vacuum (a.u.)": round(vacuum, 3),
                "Beam Power (MW)": round(beam, 2),
                "RF Power (MW)": round(rf, 2),
                "Total Power (MW)": round(total_power, 2),
                "Input Power (MW)": round(input_power, 2),
                "Plasma I (kA)": round(plasma_i, 2),
                "Plasma density (10^19/m3)": round(density, 3),
                "Neutron rate (10^6/s)": round(neutron, 3),
                "Fusion Power (MW)": round(fusion_power, 3),
                "Coolant T (K)": round(coolant, 2),
                "Divertor T (K)": round(divertor, 2),
                "Cryostat T (K)": round(cryo, 3),
                "Fuel inj (sccm)": round(fuel, 2)
            }
        else:
            # idle values
            return {
                "Magnet I (kA)": round(random.uniform(0.0, 0.6), 2),
                "PF1 current (kA)": round(random.uniform(0.0, 0.5), 2),
                "Toroidal B (T)": round(2.5 + random.uniform(-0.02, 0.02), 3),
                "Vacuum (a.u.)": round(1.0 + random.uniform(-0.005, 0.01), 3),
                "Beam Power (MW)": round(random.uniform(0.0, 0.3), 2),
                "RF Power (MW)": round(random.uniform(0.0, 0.5), 2),
                "Total Power (MW)": round(random.uniform(0.0, 1.0), 2),
                "Input Power (MW)": round(110.0 + random.uniform(-2.0, 2.0), 2),
                "Plasma I (kA)": round(random.uniform(0.0, 0.3), 2),
                "Plasma density (10^19/m3)": round(2.0 + random.uniform(-0.02, 0.02), 3),
                "Neutron rate (10^6/s)": round(random.uniform(0.0, 0.05), 3),
                "Fusion Power (MW)": round(random.uniform(0.0, 0.02), 3),
                "Coolant T (K)": round(293.0 + random.uniform(-0.4, 0.4), 2),
                "Divertor T (K)": round(300.0 + random.uniform(-0.6, 0.6), 2),
                "Cryostat T (K)": round(4.2 + random.uniform(-0.02, 0.02), 3),
                "Fuel inj (sccm)": round(5.0 + random.uniform(-0.1, 0.1), 2)
            }

    # ---------------- Apply to UI ----------------
    def _apply_values(self, vals):
        # update widgets
        for k, w in self.param_widgets.items():
            v = vals.get(k, "----")
            w.setText(str(v))
        # plant status mapping for the left schematic
        self.plant.status["Vacuum (a.u.)"] = vals.get("Vacuum (a.u.)", self.plant.status.get("Vacuum (a.u.)", 1.0))
        self.plant.status["Magnet I (kA)"] = vals.get("Magnet I (kA)", self.plant.status.get("Magnet I (kA)", 0.0))
        self.plant.status["Coolant T (K)"] = vals.get("Coolant T (K)", self.plant.status.get("Coolant T (K)", 293.0))
        self.plant.interlock_active = False
        self.plant.update()

        # create alarms if thresholds crossed
        mag = vals.get("Magnet I (kA)", 0.0)
        cool = vals.get("Coolant T (K)", 0.0)
        vac = vals.get("Vacuum (a.u.)", 1.0)
        if mag > 60.0:
            self.alarms.add("High magnet current: {:.1f} kA".format(mag), "crit")
        if cool > 310.0:
            self.alarms.add("High coolant temperature: {:.1f} K".format(cool), "warn")
        if vac < 0.15:
            self.alarms.add("Vacuum degraded: {:.3f}".format(vac), "warn")

    # ---------------- Timer step ----------------
    def _simulate_step(self):
        if self.running:
            t = time.time() - self.sim_start
            vals = self._simulate_values(True, t)
            self._apply_values(vals)
            # push normalized signal to plot (use plasma current + small noise)
            sig = (vals["Plasma I (kA)"] / 70.0) + random.uniform(-0.01, 0.01)
            self.plot.update_plot(sig)
            # record sample
            row = {"ts": time.time()}
            row.update(vals)
            self.record_buffer.append(row)
            # animate plasma brightness
            self.plant.plasma_on = True
            # runtime interlocks
            interlock, reason = self._runtime_interlock(vals)
            if interlock:
                self.alarms.add(f"INTERLOCK: {reason} — auto-aborting", "crit")
                self.plant.interlock_active = True
                self._auto_abort(reason)
        else:
            if self.frozen:
                # hold last values (do nothing)
                return
            else:
                # idle live values (not recorded)
                vals = self._simulate_values(False, 0.0)
                self._apply_values(vals)
                self.plant.plasma_on = False

    def _auto_abort(self, reason):
        # called internally when auto interlock triggers
        if not self.running:
            return
        self.running = False
        self.frozen = True
        self.plot.freeze()
        self.plant.plasma_on = False
        self.current_meta["ended_at"] = datetime.now().isoformat()
        self.current_meta["aborted"] = True
        self.current_meta["abort_reason"] = reason
        self.status_lbl.setText("Status: ABORTED (interlock)")
        self.statusBar().showMessage("Auto-abort: " + reason)
        self._save_shot(auto=True)
        self.pulse_number += 1
        self.controls.reset()

    # ---------------- Save shot / snapshot ----------------
    def _save_shot(self, auto=False):
        if not self.record_buffer:
            self.alarms.add("No recorded data to save.", "warn")
            return
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        base = f"shot_{ts}_p{self.current_meta.get('pulse_number', self.pulse_number)}"
        csv_path = os.path.join("shots", base + ".csv")
        header = ["ts"] + self.param_names
        with open(csv_path, "w", newline="") as f:
            writer = csv.writer(f)
            # write metadata at top
            writer.writerow(["# shot metadata"])
            for k, v in self.current_meta.items():
                writer.writerow([k, v])
            writer.writerow([])
            writer.writerow(header)
            for r in self.record_buffer:
                row = [r.get("ts", "")]
                for p in self.param_names:
                    row.append(r.get(p, ""))
                writer.writerow(row)
        self.alarms.add(f"Shot saved: {csv_path}", "info")
        if HAVE_H5:
            h5_path = os.path.join("shots", base + ".h5")
            with h5py.File(h5_path, "w") as hf:
                hf.attrs["created_at"] = datetime.now().isoformat()
                for k, v in self.current_meta.items():
                    hf.attrs[k] = str(v)
                n = len(self.record_buffer)
                ts_arr = np.array([r["ts"] for r in self.record_buffer], dtype="f8")
                hf.create_dataset("time", data=ts_arr)
                for p in self.param_names:
                    vals = np.array([r.get(p, 0.0) for r in self.record_buffer], dtype="f8")
                    hf.create_dataset(p, data=vals)
            self.alarms.add(f"HDF5 shot saved: {h5_path}", "info")
        if auto:
            self.statusBar().showMessage(f"Shot saved: {csv_path}")
        return csv_path

    def _save_snapshot(self):
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        base = f"snapshot_{ts}"
        csv_path = os.path.join("shots", base + ".csv")
        header = ["ts"] + self.param_names
        with open(csv_path, "w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(header)
            row = [time.time()] + [self.param_widgets[p].text() for p in self.param_names]
            writer.writerow(row)
        self.alarms.add(f"Snapshot saved: {csv_path}", "info")
        self.statusBar().showMessage(f"Snapshot saved: {csv_path}")

# ---------------- Main ----------------
def main():
    app = QtWidgets.QApplication(sys.argv)
    win = IterGuiSim()
    win.show()
    sys.exit(app.exec_())

if __name__ == "__main__":
    main()
