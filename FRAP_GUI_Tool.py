"""FRAP GUI analysis tool (Jython 2.7 / ImageJ 1.x). See bundled manual MD."""

import math

from ij import IJ, WindowManager
from ij.plugin.frame import RoiManager
from ij.process import ImageStatistics
from ij.measure import Measurements, ResultsTable
from ij.gui import Roi
from ij.plugin import ChannelSplitter

from com.itextpdf.text import Document, Rectangle
from com.itextpdf.text.pdf import PdfWriter
from com.itextpdf.awt import PdfGraphics2D

from java.io import File, FileInputStream, FileOutputStream
from java.util import Date, Properties
from java.text import SimpleDateFormat
from java.lang import Thread, Runnable, System
from java.awt import Color, BorderLayout, GridLayout, FlowLayout, Dimension, Window
from java.awt import Checkbox, Container, BasicStroke, Font, RenderingHints
from java.awt.geom import Path2D
from java.awt.image import BufferedImage
from javax.imageio import ImageIO
from javax.swing import (JFrame, JPanel, JLabel, JTextField, JButton, JComboBox,
                         JCheckBox, JRadioButton, ButtonGroup, JTextArea,
                         JFileChooser, JOptionPane, JSpinner, JScrollPane,
                         JSlider, SpinnerNumberModel, BorderFactory, JProgressBar,
                         Timer)
from javax.swing import SwingUtilities
from javax.swing.event import ChangeListener
from java.awt.event import ActionListener

# Export folder: set a fixed path, or r"" to remember last used / image folder.
DEFAULT_EXPORT_DIR = r""

# Single-instance handle: a stale FRAP window left over from an earlier Run
# in the same JVM is closed when a new one is created.
_FRAP_GUI = []

def _is_nan(v):
    if v is None:
        return False
    try:
        return v != v
    except Exception:
        return False

def _fmt(v, unit=""):
    if v is None or _is_nan(v):
        return "NA"
    return "%.4g%s" % (v, unit)

def _csv_escape(s):
    if s is None:
        return '""'
    txt = str(s).replace("\r\n", " ").replace("\n", " ").replace("\r", " ")
    txt = txt.replace('"', '""')
    return '"%s"' % txt

def _safe_filename(name, fallback="image"):
    """Make an image title safe for use as a file-name prefix."""
    if name is None:
        return fallback
    txt = str(name).strip()
    if not txt:
        return fallback
    for ch in '\\/:*?"<>|':
        txt = txt.replace(ch, "_")
    txt = txt.replace("\r", " ").replace("\n", " ").replace("\t", " ")
    txt = "_".join(txt.split())
    return txt[:120] or fallback

def _figure_base(path):
    """Strip a trailing .pdf/.png so paired outputs share one stem."""
    p = path.lower()
    if p.endswith(".pdf") or p.endswith(".png"):
        return path[:-4]
    return path

def _open_export_stream(path):
    """Open an output stream. If the target is locked by another process
    (e.g. the figure still open in Illustrator/Reader), fall back to _v2, _v3 ...
    Returns (FileOutputStream, actual_path). Re-raises the last error if every
    candidate is unavailable."""
    base = _figure_base(path)
    if path.lower().endswith(".pdf"):
        ext = ".pdf"
    elif path.lower().endswith(".png"):
        ext = ".png"
    else:
        ext = ""
    candidates = [path]
    for i in range(2, 12):
        candidates.append("%s_v%d%s" % (base, i, ext))
    last_err = None
    for cand in candidates:
        try:
            return FileOutputStream(cand), cand
        except Exception as e:
            last_err = e
    raise last_err

# Self-drawn Java2D plot (used for both on-screen preview and vector PDF)

def _nice_step(lo, hi, target=5):
    if hi <= lo:
        return 1.0
    raw = (hi - lo) / float(target)
    mag = 10.0 ** math.floor(math.log10(raw))
    norm = raw / mag
    for mult in (1.0, 2.0, 2.5, 5.0, 10.0):
        if norm <= mult:
            return mult * mag
    return 10.0 * mag

def _axis_ticks(lo, hi, step):
    out = []
    v = math.ceil(lo / step) * step
    while v <= hi + 1e-9:
        out.append(v)
        v += step
    return out

def _tick_str(v):
    if abs(v) < 1e-12:
        return "0"
    return "%.3g" % v

def _draw_plot(g, res, W, H):
    left, right, top, bottom = 96.0, 22.0, 30.0, 48.0
    pw = W - left - right
    ph = H - top - bottom
    if pw < 40:
        pw = 40.0
    if ph < 40:
        ph = 40.0

    xs = [t for t in res.t if not _is_nan(t)]
    xmin = 0.0
    xmax = max(xs) if xs else 1.0
    ys = [v for v in res.norm if not _is_nan(v)]
    ymin = min(ys) if ys else 0.0
    ymax = max(ys) if ys else 1.0
    if res.fit_y:
        fy = [v for v in res.fit_y if not _is_nan(v)]
        if fy:
            ymin = min(ymin, min(fy))
            ymax = max(ymax, max(fy))
    pad = 0.08 * (ymax - ymin) if ymax > ymin else 0.1
    ylo = ymin - pad if ymin < 0.0 else max(0.0, ymin - pad)
    yhi = ymax + pad
    if yhi <= ylo:
        yhi = ylo + 1.0
    if xmax <= xmin:
        xmax = xmin + 1.0

    def I(v):
        return int(round(v))

    def X(x):
        return I(left + (x - xmin) / (xmax - xmin) * pw)

    def Y(y):
        return I(top + (yhi - y) / (yhi - ylo) * ph)

    g.setFont(Font("SansSerif", Font.PLAIN, 12))
    g.setRenderingHint(RenderingHints.KEY_ANTIALIASING,
                       RenderingHints.VALUE_ANTIALIAS_ON)

    # Grid: dashed, 50% opaque gray.
    grid_color = Color(0x99, 0x99, 0x99, 128)
    grid_stroke = BasicStroke(1.0, BasicStroke.CAP_BUTT,
                              BasicStroke.JOIN_MITER, 10.0,
                              [4.0, 4.0], 0.0)
    g.setColor(grid_color)
    g.setStroke(grid_stroke)
    for xt in _axis_ticks(xmin, xmax, _nice_step(xmin, xmax, 6)):
        g.drawLine(I(X(xt)), I(top), I(X(xt)), I(top + ph))
    for yt in _axis_ticks(ylo, yhi, _nice_step(ylo, yhi, 5)):
        g.drawLine(I(left), I(Y(yt)), I(left + pw), I(Y(yt)))

    # Frame.
    g.setColor(Color.BLACK)
    g.setStroke(BasicStroke(1.0))
    g.drawRect(I(left), I(top), I(pw), I(ph))

    # Tick labels.
    fm = g.getFontMetrics()
    g.setColor(Color.BLACK)
    for xt in _axis_ticks(xmin, xmax, _nice_step(xmin, xmax, 6)):
        s = _tick_str(xt)
        g.drawString(s, I(X(xt) - fm.stringWidth(s) / 2.0), I(top + ph + 16.0))
    for yt in _axis_ticks(ylo, yhi, _nice_step(ylo, yhi, 5)):
        s = _tick_str(yt)
        g.drawString(s, I(left - fm.stringWidth(s) - 8.0), I(Y(yt) + 4.0))

    # Axis labels.
    unit = res.time_unit or "s"
    x_label = "Time (" + unit + ")"
    y_label = "Normalized intensity"
    g.drawString(x_label, I(left + pw / 2.0 - fm.stringWidth(x_label) / 2.0),
                 I(top + ph + 36.0))
    g.translate(left - 34.0, top + ph / 2.0)
    g.rotate(-math.pi / 2.0)
    g.drawString(y_label, I(-fm.stringWidth(y_label) / 2.0), 4)
    g.rotate(math.pi / 2.0)
    g.translate(-(left - 34.0), -(top + ph / 2.0))

    # Title.
    title = "Normalized FRAP: " + res.title
    g.drawString(title, I(left + pw / 2.0 - fm.stringWidth(title) / 2.0), 18)

    # Measured curve (black line + x markers).
    pts = []
    for xt, yv in zip(res.t, res.norm):
        if not _is_nan(yv):
            pts.append((xt, yv))
    if pts:
        g.setColor(Color.BLACK)
        g.setStroke(BasicStroke(16.0 / 10.0))
        path = Path2D.Double()
        first = True
        for x, y in pts:
            px, py = X(x), Y(y)
            if first:
                path.moveTo(px, py)
                first = False
            else:
                path.lineTo(px, py)
        g.draw(path)
        s = 3
        g.setStroke(BasicStroke(1.0))
        for x, y in pts:
            px, py = X(x), Y(y)
            g.drawLine(I(px - s), I(py - s), I(px + s), I(py + s))
            g.drawLine(I(px - s), I(py + s), I(px + s), I(py - s))

    # Fit line (blue).
    if res.fit_ok and len(res.fit_y) >= 2 and len(res.fit_x) == len(res.fit_y):
        fpts = []
        for i in range(len(res.fit_x)):
            if not _is_nan(res.fit_y[i]):
                fpts.append((res.fit_x[i], res.fit_y[i]))
        if fpts:
            g.setColor(Color.BLUE)
            g.setStroke(BasicStroke(16.0 / 10.0))
            fpath = Path2D.Double()
            first = True
            for x, y in fpts:
                px, py = X(x), Y(y)
                if first:
                    fpath.moveTo(px, py)
                    first = False
                else:
                    fpath.lineTo(px, py)
            g.draw(fpath)

class _PlotPanel(JPanel):
    """Swing panel that renders the FRAP plot with the shared Java2D routine."""

    def __init__(self, res):
        JPanel.__init__(self)
        self.res = res
        self.setBackground(Color.WHITE)
        self.setOpaque(True)
        self.setPreferredSize(Dimension(760, 500))

    def paintComponent(self, g):
        # JPanel.paintComponent is protected and not exposed on the Jython
        # mirror; fill the background manually instead of calling super.
        g2 = g.create()
        try:
            g2.setColor(self.getBackground())
            g2.fillRect(0, 0, self.getWidth(), self.getHeight())
            _draw_plot(g2, self.res, self.getWidth(), self.getHeight())
        finally:
            g2.dispose()

# Result container

class FrapResult(object):
    def __init__(self):
        self.title = ""
        self.n_frames = 0
        self.channel = 1
        self.dt = 1.0
        self.time_unit = "s"
        self.dt_source = "default"
        self.bf = 0                 # 0-based bleach frame
        self.pre_used = 0           # pre-bleach frames actually averaged
        self.fit_end = 0            # 0-based exclusive end frame used for fit
        self.model = "offset"
        self.has_ref = False
        self.has_bg = False
        self.Bpre = 0.0
        self.Npre = 0.0
        self.reg_done = False
        self.reg_requested = False
        self.reg_method = ""
        self.nch = 1
        self.nz = 1
        self.nt = 1
        self.minB_frame = None
        self.minB_value = None
        # per-frame curves
        self.t = []
        self.I_roi = []
        self.I_ref = []
        self.I_bg = []
        self.B = []
        self.N = []
        self.norm = []
        self.roi_x = []
        self.roi_y = []
        self.roi_w = []
        self.roi_h = []
        self.roi_keyframe = []
        # fit metrics
        self.params = []
        self.formula = ""
        self.k = None
        self.tau = None
        self.thalf = None
        self.plateau = None
        self.F0 = None
        self.fmobile = None
        self.fimmobile = None
        self.r2 = None
        self.fit_ok = False
        self.fit_x = []
        self.fit_y = []
        self.fitter = None
        self.warnings = []
        self.base_warnings = []
        # engine / multi-start fit detail
        self.engine = "python-ols-grid-v2"
        self.converged = True
        self.fit_coeffs = []
        self.fit_klist = []
        self.k1 = None
        self.k2 = None
        self.tau1 = None
        self.tau2 = None
        self.amp1 = None
        self.amp2 = None
        self.frac_fast = None
        self.frac_slow = None
        self.suggest_end = None
        self.refit_count = 0
        self.last_refit_time = ""
        # run snapshot (audit trail)
        self.run_time = ""
        self.pre_frames_input = 0
        self.baseline_input = 1
        self.auto_bf = True
        self.model_input = ""

# Core analysis module

class FrapAnalyzer(object):

    DOUBLE_GRID_N = 12
    SINGLE_GRID_N = 40
    PLATEAU_TOL = 0.05

    def __init__(self):
        self.result = None
        self.audit = []

    # ---- optional drift correction via StackReg ----
    def _register(self, res, imp, phase_cb=None):
        cl = IJ.getClassLoader()
        missing = []
        for cn in ("StackReg_", "TurboReg_"):
            try:
                cl.loadClass(cn)
            except Exception:
                missing.append(cn)
        if missing:
            res.warnings.append(
                "Registration skipped: plugin(s) not found (%s). Restart Fiji "
                "after installing StackReg_.jar and TurboReg_.jar."
                % ", ".join(missing))
            self._emit(phase_cb, "analyze")
            return
        before = self._fingerprint(imp)
        try:
            imp.setSlice(1)
            imp.show()
            IJ.selectWindow(imp.getTitle())
            self._start_credits_watcher()
            self._emit(phase_cb, "registration")
            IJ.runPlugIn("StackReg_", "")
            self._emit(phase_cb, "analyze")
            after = self._fingerprint(imp)
            if self._sig_changed(before, after):
                res.reg_done = True
                res.reg_method = "StackReg (method chosen in its dialog)"
            else:
                res.warnings.append(
                    "Registration appears NOT applied: the StackReg dialog "
                    "may have been cancelled, or there was almost no motion "
                    "to align. Analysis continues on the unregistered stack.")
        except Exception as e:
            res.warnings.append("Registration failed, continue unregistered: "
                                + str(e))
            self._emit(phase_cb, "analyze")

    @staticmethod
    def _emit(cb, phase):
        if cb is None:
            return
        try:
            cb(phase)
        except Exception:
            pass

    def _fingerprint(self, imp):
        st = imp.getImageStack()
        w = imp.getWidth()
        h = imp.getHeight()
        n = st.getSize()
        stride = max(1, int(round(math.sqrt(float(w * h)) / 48.0)))
        frame_step = max(1, n // 12) if n > 24 else 1
        sig = []
        for s in range(1, n + 1, frame_step):
            ip = st.getProcessor(s)
            px = ip.getPixels()
            row = []
            for y in range(0, h, stride):
                base = y * w
                for x in range(0, w, stride):
                    row.append(float(px[base + x]))
            sig.append((s, row))
        return sig

    def _sig_changed(self, before, after):
        if len(before) != len(after):
            return True
        diff = 0.0
        cnt = 0
        for (sb, b_s), (sa, a_s) in zip(before, after):
            if sb != sa or len(b_s) != len(a_s):
                return True
            for b, a in zip(b_s, a_s):
                if _is_nan(b) or _is_nan(a):
                    continue
                diff += abs(a - b)
                cnt += 1
        if cnt == 0:
            return False
        return (diff / cnt) > 1e-3

    def _start_credits_watcher(self):
        t = Thread(_CreditsWatcher(self))
        t.setDaemon(True)
        t.start()

    def _credits_loop(self):
        for _ in range(300):
            try:
                for w in Window.getWindows():
                    if str(w.getTitle()) == "StackReg" and w.isVisible():
                        cb = self._find_credits(w)
                        if cb is not None:
                            parent = cb.getParent()
                            try:
                                if parent is not None:
                                    parent.remove(cb)
                                    parent.validate()
                                else:
                                    cb.setVisible(False)
                            except Exception:
                                cb.setVisible(False)
                            return
            except Exception:
                pass
            Thread.sleep(100)

    def _find_credits(self, comp):
        if isinstance(comp, Checkbox):
            if str(comp.getLabel()) == "Credits":
                return comp
        if isinstance(comp, Container):
            for c in comp.getComponents():
                r = self._find_credits(c)
                if r is not None:
                    return r
        return None

    # ---- main pipeline ----
    def run(self, channel, dt_override, baseline, model, auto_bf, manual_bf,
            pre_frames, fit_end_override, do_reg, roi_map=None, phase_cb=None,
            manual_keyframes=None):
        res = FrapResult()

        imp = WindowManager.getCurrentImage()
        if imp is None:
            raise RuntimeError("No active image window. Open a FRAP stack first.")
        res.title = imp.getTitle()
        src_imp = imp
        split_imps = None

        nch = imp.getNChannels()
        nz = imp.getNSlices()
        nt = imp.getNFrames()
        res.nch, res.nz, res.nt = nch, nz, nt
        try:
            if nch > 1:
                split_imps = ChannelSplitter.split(imp)
                imp = split_imps[channel - 1]
            stack = imp.getImageStack()
            n_full = stack.getSize()
            if nz > 1:
                res.warnings.append(
                    "Stack has %d Z slices; this tool treats it as a 2D+t "
                    "stack. Average Z before analysis if needed." % nz)
            if nt <= 1 and nch <= 1 and n_full <= 1:
                raise RuntimeError(
                    "This is a single 2D image, not a time-lapse stack. "
                    "Open the FRAP time series (CZI/TIF sequence) first.")
            if n_full < 2:
                raise RuntimeError("Stack has fewer than 2 frames; not a valid FRAP stack.")

            cal = imp.getCalibration()
            meta_dt = self._metadata_dt(src_imp, cal)
            if dt_override and dt_override > 0:
                dt = float(dt_override)
                res.dt_source = "manual"
            elif meta_dt is not None:
                dt = meta_dt
                res.dt_source = "metadata"
            else:
                dt = 1.0
                res.dt_source = "default"
                res.warnings.append(
                    "Frame interval is 0/missing; using frame index. "
                    "k unit is per frame.")
            res.dt = dt
            res.time_unit = cal.getTimeUnit() or "frame"
            res.channel = channel

            if do_reg:
                res.reg_requested = True
                self._register(res, imp, phase_cb)
                stack = imp.getImageStack()
                n_full = stack.getSize()
            else:
                self._emit(phase_cb, "analyze")

            rm = RoiManager.getInstance()
            rois = rm.getRoisAsArray() if rm is not None else []
            rois = list(rois) if rois is not None else []

            roi_map = roi_map or {}
            roi_roi = roi_map.get("bleach")
            roi_ref = roi_map.get("ref")
            roi_bg = roi_map.get("bg")
            any_mapped = any(r is not None for r in (roi_roi, roi_ref, roi_bg))
            if not any_mapped:
                # Nothing assigned in the panel: fall back to RoiManager order.
                if len(rois) >= 1:
                    roi_roi = rois[0]
                if len(rois) >= 2:
                    roi_ref = rois[1]
                if len(rois) >= 3:
                    roi_bg = rois[2]
            if roi_roi is None:
                raise RuntimeError("No bleach ROI. Assign it in the ROI panel "
                                   "(or add it to RoiManager).")
            for r in (roi_roi, roi_ref, roi_bg):
                if r is not None and r.getType() >= Roi.LINE:
                    raise RuntimeError("Line/point ROI is not supported. Use an area ROI.")
            # Reference and background must be different regions, otherwise the
            # reference correction divides by ~0 and every frame becomes NaN.
            if roi_ref is not None and roi_bg is not None:
                try:
                    br, bb = roi_ref.getBounds(), roi_bg.getBounds()
                    same = (br.x == bb.x and br.y == bb.y and
                            br.width == bb.width and br.height == bb.height)
                except Exception:
                    same = False
                if same:
                    res.warnings.append(
                        "Reference ROI and Background ROI are the same region; "
                        "reference correction disabled.")
                    roi_ref = None
            res.has_ref = roi_ref is not None
            res.has_bg = roi_bg is not None

            n = n_full
            res.n_frames = n_full
            manual_end = bool(fit_end_override and fit_end_override > 0)
            fit_end = min(n_full, int(fit_end_override)) if manual_end else n_full
            res.fit_end = fit_end

            # Manual ROI segments: keyframes are 0-based frame indices.
            # The position recorded at a keyframe stays active until the next
            # keyframe of the same role. Each role can own its own keyframes.
            kf_by_role = {}
            if manual_keyframes:
                if isinstance(manual_keyframes, dict):
                    kf_items = list(manual_keyframes.items())
                else:
                    kf_items = [("bleach", manual_keyframes)]
                for role, kfs in kf_items:
                    m = {}
                    for item in (kfs or []):
                        try:
                            kf = int(item.get("frame", 0))
                            x = float(item.get("x", 0))
                            y = float(item.get("y", 0))
                            w = float(item.get("w", 0))
                            h = float(item.get("h", 0))
                            if 0 <= kf < n and w > 0 and h > 0:
                                m[kf] = (x, y, w, h)
                        except Exception:
                            continue
                    if m:
                        kf_by_role[role] = m

            def _bounds_series(base_roi, kfs):
                b = base_roi.getBounds()
                out, keys = [], []
                active = None
                for i in range(n):
                    if kfs and i in kfs:
                        active = i
                    if active is not None:
                        out.append(kfs[active])
                    else:
                        out.append((float(b.x), float(b.y),
                                    float(b.width), float(b.height)))
                    keys.append(active)
                return out, keys

            def _roi_at(role_roi, series, keys, i):
                if series is None or keys[i] is None:
                    return role_roi
                bx, by, bw, bh = series[i]
                r = Roi(bx, by, bw, bh)
                try:
                    stroke = role_roi.getStroke()
                    if stroke is not None and stroke.getPaint() is not None:
                        r.setStroke(stroke)
                except Exception:
                    pass
                return r

            roi_series, roi_keys = _bounds_series(roi_roi, kf_by_role.get("bleach"))
            if roi_ref is not None:
                ref_series, ref_keys = _bounds_series(roi_ref, kf_by_role.get("ref"))
            else:
                ref_series, ref_keys = None, None
            if roi_bg is not None:
                bg_series, bg_keys = _bounds_series(roi_bg, kf_by_role.get("bg"))
            else:
                bg_series, bg_keys = None, None

            m_roi, m_ref, m_bg = [], [], []
            roi_x_out, roi_y_out, roi_w_out, roi_h_out, key_out = [], [], [], [], []
            for i in range(n):
                ip = stack.getProcessor(i + 1)
                ip.setRoi(_roi_at(roi_roi, roi_series, roi_keys, i))
                st = ImageStatistics.getStatistics(ip, Measurements.MEAN, cal)
                m_roi.append(float(st.mean))

                if roi_ref is not None:
                    ip.setRoi(_roi_at(roi_ref, ref_series, ref_keys, i))
                    st = ImageStatistics.getStatistics(ip, Measurements.MEAN, cal)
                    m_ref.append(float(st.mean))
                else:
                    m_ref.append(0.0)

                if roi_bg is not None:
                    ip.setRoi(_roi_at(roi_bg, bg_series, bg_keys, i))
                    st = ImageStatistics.getStatistics(ip, Measurements.MEAN, cal)
                    m_bg.append(float(st.mean))
                else:
                    m_bg.append(0.0)

                bx, by, bw, bh = roi_series[i]
                roi_x_out.append(bx)
                roi_y_out.append(by)
                roi_w_out.append(bw)
                roi_h_out.append(bh)
                key_out.append(roi_keys[i] + 1 if roi_keys[i] is not None else "")

            res.I_roi, res.I_ref, res.I_bg = m_roi, m_ref, m_bg
            res.roi_x, res.roi_y = roi_x_out, roi_y_out
            res.roi_w, res.roi_h = roi_w_out, roi_h_out
            res.roi_keyframe = key_out

            B = [m_roi[i] - m_bg[i] for i in range(n)]
            N = [m_ref[i] - m_bg[i] for i in range(n)]
            if not res.has_ref:
                # No reference ROI: keep N as zeros, otherwise N would be
                # (-background) and the N_corr column would look meaningless.
                N = [0.0 for i in range(n)]
            res.B, res.N = B, N

            if res.has_ref:
                valid_n = [v for v in N if not _is_nan(v)]
                if (not valid_n) or max(valid_n) <= 0:
                    res.warnings.append(
                        "Reference ROI is not brighter than the background "
                        "(ref - bg <= 0); reference correction disabled.")
                    res.has_ref = False

            valid = [i for i in range(n) if i >= 1 and i <= n - 3]
            pool = valid if valid else list(range(n))
            if auto_bf:
                bf = self._detect_trough(B, pool)
            else:
                bf = max(0, min(int(manual_bf), n - 1))

            imin, imin_val = None, None
            for i in range(n):
                if not _is_nan(B[i]):
                    if imin_val is None or B[i] < imin_val:
                        imin, imin_val = i, B[i]
            res.minB_frame = imin + 1 if imin is not None else None
            res.minB_value = imin_val

            if bf == 0:
                raise RuntimeError("Bleach frame is frame 1: no pre-bleach frames to normalize.")
            if fit_end <= bf + 1:
                diag = (" Lowest background-corrected ROI mean: frame %d = %.3f."
                        % (res.minB_frame if res.minB_frame is not None else -1,
                           res.minB_value if res.minB_value is not None else float('nan')))
                if manual_end:
                    msg = ("Fit end frame %d is not after the bleach frame %d "
                           "(%d frames total). Enter a fit end frame after frame "
                           "%d, or leave it blank to use the last frame.%s"
                           % (fit_end, bf + 1, n_full, bf + 1, diag))
                else:
                    msg = ("No recovery frame after the detected bleach frame %d "
                           "of %d. Uncheck 'Auto detect bleach frame' and enter "
                           "the true bleach frame (1-based), or verify that the "
                           "Bleach ROI points to the bright bleached region, not "
                           "the reference/background ROI.%s"
                           % (bf + 1, n_full, diag))
                raise RuntimeError(msg)
            res.bf = bf

            lo = max(0, bf - int(pre_frames)) if (pre_frames and pre_frames > 0) else 0
            if bf - lo < 1:
                raise RuntimeError("No pre-bleach frame available before frame %d." % (bf + 1))
            Bpre = sum(B[lo:bf]) / (bf - lo)
            Npre = (sum(N[lo:bf]) / (bf - lo)) if res.has_ref else 1.0
            res.pre_used = bf - lo
            if pre_frames and pre_frames > res.pre_used:
                res.warnings.append(
                    "Requested %d pre-bleach frames; only %d exist before the bleach frame."
                    % (int(pre_frames), res.pre_used))
            if Bpre <= 0:
                raise RuntimeError(
                    "Pre-bleach background-corrected mean <= 0. Check background ROI or image quality.")
            res.Bpre, res.Npre = Bpre, Npre

            norm = []
            for i in range(n):
                if res.has_ref:
                    if N[i] <= 0:
                        res.warnings.append(
                            "Frame %d: reference corrected mean <= 0; normalization may be biased."
                            % (i + 1))
                        v = float('nan')
                    else:
                        v = (B[i] / Bpre) / (N[i] / Npre)
                else:
                    v = B[i] / Bpre
                norm.append(v)
            res.norm = norm
            res.t = [i * dt for i in range(n)]

            nb = max(1, min(int(baseline), n - bf))
            f0_vals = [v for v in norm[bf:bf + nb] if not _is_nan(v)]
            if f0_vals:
                res.F0 = sum(f0_vals) / len(f0_vals)
            else:
                res.F0 = None
                res.warnings.append("No valid non-NaN frame in the F0 baseline window; F0 is NA.")

            res.pre_frames_input = pre_frames
            res.baseline_input = baseline
            res.auto_bf = auto_bf
            res.model_input = model
            res.run_time = SimpleDateFormat("yyyy-MM-dd HH:mm:ss").format(Date())
            res.base_warnings = list(res.warnings)
            res.suggest_end = self._suggest_end(res)
            if not manual_end:
                res.fit_end = max(bf + 3, min(n, res.suggest_end))
            self._fit(res, model)

            self._record_audit(res)
            self.result = res
            return res
        finally:
            # Sibling channel ImagePlus objects are intentionally left open;
            # closing them was found to be an unverified memory-cleanup step.
            pass

    @staticmethod
    def _detect_trough(B, pool):
        n = len(B)
        P = B[0]
        best, best_score = None, None
        for i in pool:
            if i <= 0 or i >= n - 1:
                continue
            valley = B[i] <= B[i - 1] and B[i] <= B[i + 1]
            below = (P - B[i]) / P if P > 0 else 0.0
            drop_prev = (B[i - 1] - B[i]) / P if P > 0 else 0.0
            if valley and below > 0.05:
                if best_score is None or drop_prev > best_score:
                    best, best_score = i, drop_prev
        if best is not None:
            return best
        return min(pool, key=lambda i: B[i])

    @staticmethod
    def _ols(X, y):
        p = len(X[0])
        XtX = [[0.0] * p for _ in range(p)]
        Xty = [0.0] * p
        for xi, yi in zip(X, y):
            for a in range(p):
                Xty[a] += xi[a] * yi
                for b in range(p):
                    XtX[a][b] += xi[a] * xi[b]
        A = [XtX[i][:] + [Xty[i]] for i in range(p)]
        for col in range(p):
            piv, best = col, abs(A[col][col])
            for r in range(col + 1, p):
                if abs(A[r][col]) > best:
                    best, piv = abs(A[r][col]), r
            if best < 1e-12:
                return None
            A[col], A[piv] = A[piv], A[col]
            pv = A[col][col]
            for j in range(col, p + 1):
                A[col][j] /= pv
            for r in range(p):
                if r != col:
                    f = A[r][col]
                    if f:
                        for j in range(col, p + 1):
                            A[r][j] -= f * A[col][j]
        return [A[i][p] for i in range(p)]

    @staticmethod
    def _design(model, klist, x):
        if model == "double":
            k1, k2 = klist
            return [1.0 - math.exp(-k1 * x), 1.0 - math.exp(-k2 * x), 1.0]
        u = 1.0 - math.exp(-klist[0] * x)
        if model == "nooffset":
            return [u]
        return [u, 1.0]

    @staticmethod
    def _sse_from_u(coef, u_vecs, yf):
        p = len(coef)
        s = 0.0
        for idx, yi in enumerate(yf):
            pred = 0.0
            for j in range(p):
                pred += coef[j] * u_vecs[j][idx]
            d = pred - yi
            s += d * d
        return s

    @staticmethod
    def _k_grid(xmax, xmin, n=40):
        kmin = 1.0 / (2.0 * xmax)
        kmax = 2.0 / (xmin + 1e-9)
        if kmax <= kmin:
            kmax = kmin * 10.0
        lo, hi = math.log(kmin), math.log(kmax)
        if n <= 1:
            return [math.sqrt(kmin * kmax)], kmin, kmax
        grid = [math.exp(lo + (hi - lo) * i / (n - 1)) for i in range(n)]
        return grid, kmin, kmax

    @staticmethod
    def _eval_model(coef, model, klist, x):
        d = FrapAnalyzer._design(model, klist, x)
        return sum(c * b for c, b in zip(coef, d))

    @staticmethod
    def _source_file(imp):
        try:
            fi = imp.getOriginalFileInfo()
            if fi is None:
                return None
            d = fi.directory
            f = fi.fileName
            if not f:
                return None
            jf = File(d, f) if d else File(f)
            if jf.exists():
                return jf.getAbsolutePath()
        except Exception:
            pass
        return None

    @staticmethod
    def _meta_map_value(meta, sub):
        for k in meta.keySet():
            if sub in str(k):
                try:
                    v = float(str(meta.get(k)).strip())
                    if not _is_nan(v):
                        return v
                except Exception:
                    pass
        return None

    @staticmethod
    def _meta_map_text(meta, sub):
        for k in meta.keySet():
            if sub in str(k):
                return str(meta.get(k)).strip()
        return None

    @staticmethod
    def _to_seconds(value, unit):
        if value is None or value <= 0:
            return None
        u = (unit or "s").strip().lower()
        if u.startswith("ms") or u in ("msec", "msecs", "millisecond", "milliseconds"):
            return value / 1000.0
        if u in ("us", "usec", "usecs", "microsecond", "microseconds"):
            return value / 1e6
        if u.startswith("min"):
            return value * 60.0
        return value

    @staticmethod
    def _reader_metadata_dt(imp):
        path = FrapAnalyzer._source_file(imp)
        if not path:
            return None
        reader = None
        try:
            from loci.formats import ImageReader
            reader = ImageReader()
            reader.setId(path)
            meta = reader.getGlobalMetadata()
            if meta is None:
                return None
            inc = FrapAnalyzer._meta_map_value(
                meta, "Information|Image|T|Interval|Increment")
            if inc is not None and inc > 0:
                return inc
            val = FrapAnalyzer._meta_map_value(
                meta, "TimeSeriesSetup|Interval|TimeSpan|Value")
            if val is not None and val > 0:
                unit = FrapAnalyzer._meta_map_text(
                    meta, "TimeSeriesSetup|Interval|TimeSpan|DefaultUnitFormat")
                return FrapAnalyzer._to_seconds(val, unit)
            return None
        except Exception:
            return None
        finally:
            try:
                if reader is not None:
                    reader.close()
            except Exception:
                pass

    @staticmethod
    def _metadata_dt(imp, cal):
        candidates = []
        fi = cal.frameInterval if cal is not None else None
        if fi is not None and not _is_nan(fi):
            candidates.append(fi)
        rd = FrapAnalyzer._reader_metadata_dt(imp)
        if rd is not None:
            candidates.append(rd)
        for key in ("FrameInterval", "frameInterval", "Frame interval",
                    "FrameInterval_s", "frame_interval"):
            try:
                v = imp.getNumericProperty(key)
                if v:
                    candidates.append(v)
            except Exception:
                pass
        for v in candidates:
            if v and v > 0 and not _is_nan(v):
                return float(v)
        return None

    # ---- fitting (OLS grid + cached exp + local refinement) ----
    def _reset_fit(self, res):
        res.params = []
        res.formula = ""
        res.fit_x = []
        res.fit_y = []
        res.fitter = None
        res.k = res.tau = res.thalf = res.plateau = None
        res.fmobile = res.fimmobile = res.r2 = None
        res.k1 = res.k2 = res.tau1 = res.tau2 = None
        res.amp1 = res.amp2 = res.frac_fast = res.frac_slow = None
        res.fit_coeffs = []
        res.fit_klist = []
        res.converged = True
        res.fit_ok = False

    def _search(self, model, xf, yf, xmin, xmax):
        if model == "double":
            grid, kmin, kmax = self._k_grid(xmax, xmin, n=self.DOUBLE_GRID_N)
            ones = [1.0] * len(xf)
            u_cache = {k: [1.0 - math.exp(-k * x) for x in xf] for k in grid}
            best = None
            for i2, k2 in enumerate(grid):
                u2 = u_cache[k2]
                for i1 in range(i2, len(grid)):
                    k1 = grid[i1]
                    u1 = u_cache[k1]
                    X = [[u1[r], u2[r], 1.0] for r in range(len(xf))]
                    coef = self._ols(X, yf)
                    if coef is None:
                        continue
                    s = self._sse_from_u(coef, (u1, u2, ones), yf)
                    if best is None or s < best[2]:
                        best = (coef, [k1, k2], s)
            if best is None:
                return None

            # Local refinement around the coarse best (k1 fast, k2 slow):
            # 7-point log-spaced sub-grid around each coarse rate.
            bk1, bk2 = best[1]
            lo1 = max(kmin * 0.5, bk1 / 2.5)
            hi1 = min(kmax * 2.0, bk1 * 2.5)
            lo2 = max(kmin * 0.5, bk2 / 2.5)
            hi2 = min(kmax * 2.0, bk2 * 2.5)
            sub1 = [math.exp(math.log(lo1) + (math.log(hi1) - math.log(lo1)) * j / 6.0)
                    for j in range(7)]
            sub2 = [math.exp(math.log(lo2) + (math.log(hi2) - math.log(lo2)) * j / 6.0)
                    for j in range(7)]
            for k2 in sub2:
                u2 = [1.0 - math.exp(-k2 * x) for x in xf]
                for k1 in sub1:
                    if k1 < k2:
                        continue
                    u1 = [1.0 - math.exp(-k1 * x) for x in xf]
                    X = [[u1[r], u2[r], 1.0] for r in range(len(xf))]
                    coef = self._ols(X, yf)
                    if coef is None:
                        continue
                    s = self._sse_from_u(coef, (u1, u2, ones), yf)
                    if s < best[2]:
                        best = (coef, [k1, k2], s)

            boundary = (best[1][0] <= kmin * 1.01 or best[1][0] >= kmax * 0.99 or
                        best[1][1] <= kmin * 1.01 or best[1][1] >= kmax * 0.99)
            return best[0], best[1], best[2], boundary

        grid, kmin, kmax = self._k_grid(xmax, xmin, n=self.SINGLE_GRID_N)
        ones = [1.0] * len(xf)
        best = None
        for k in grid:
            u = [1.0 - math.exp(-k * x) for x in xf]
            if model == "nooffset":
                X = [[v] for v in u]
                vecs = (u,)
            else:
                X = [[v, 1.0] for v in u]
                vecs = (u, ones)
            coef = self._ols(X, yf)
            if coef is None:
                continue
            s = self._sse_from_u(coef, vecs, yf)
            if best is None or s < best[2]:
                best = (coef, [k], s)
        if best is None:
            return None

        k0 = best[1][0]
        lo, hi = k0 / 3.0, k0 * 3.0
        fine = [math.exp(math.log(lo) + (math.log(hi) - math.log(lo)) * i / 19.0)
                for i in range(20)]
        for k in fine:
            u = [1.0 - math.exp(-k * x) for x in xf]
            if model == "nooffset":
                X = [[v] for v in u]
                vecs = (u,)
            else:
                X = [[v, 1.0] for v in u]
                vecs = (u, ones)
            coef = self._ols(X, yf)
            if coef is None:
                continue
            s = self._sse_from_u(coef, vecs, yf)
            if s < best[2]:
                best = (coef, [k], s)
        boundary = best[1][0] <= kmin * 1.01 or best[1][0] >= kmax * 0.99
        return best[0], best[1], best[2], boundary

    def _fit(self, res, model, end=None):
        res.model = model
        if end is not None:
            res.fit_end = int(end)
        n, bf = res.fit_end, res.bf
        xf, yf = [], []
        for i in range(bf, n):
            yi = res.norm[i]
            if not _is_nan(yi):
                xf.append(res.t[i])
                yf.append(yi)

        self._reset_fit(res)
        if len(yf) < 3:
            res.warnings.append("Fewer than 3 fit points; fit skipped.")
            return

        try:
            xmin = xf[0] if xf[0] > 0 else 1e-9
            xmax = xf[-1] if xf[-1] > 0 else xmin
            found = self._search(model, xf, yf, xmin, xmax)
            if found is None:
                res.warnings.append("Fit failed: OLS system singular.")
                return
            coef, klist, sse, boundary = found
            res.fit_coeffs = coef
            res.fit_klist = klist
            res.params = coef
            res.fit_x = list(xf)
            res.fit_y = [self._eval_model(coef, model, klist, x) for x in xf]

            sst = sum((y - sum(yf) / len(yf)) ** 2 for y in yf)
            res.r2 = 1.0 - sse / sst if sst > 1e-12 else None
            res.converged = not boundary

            if model == "double":
                a1, a2, c = coef
                res.amp1, res.amp2 = a1, a2
                res.k1, res.k2 = klist
                res.plateau = a1 + a2 + c
                res.k = klist[0]
                res.tau1 = 1.0 / klist[0] if klist[0] > 0 else None
                res.tau2 = 1.0 / klist[1] if klist[1] > 0 else None
                if a1 < 0 or a2 < 0:
                    res.warnings.append(
                        "Double-exp has negative amplitude (a1=%.3f, a2=%.3f); "
                        "check noise or model choice." % (a1, a2))
                tot = a1 + a2
                if abs(tot) > 1e-9 and a1 >= 0 and a2 >= 0:
                    res.frac_fast = a1 / tot
                    res.frac_slow = a2 / tot
                res.formula = "y = c + a1(1-e^-k1 t) + a2(1-e^-k2 t)"
            elif model == "nooffset":
                res.plateau = coef[0]
                res.k = klist[0]
                res.formula = "y = a(1-e^-k t)"
            else:
                res.plateau = coef[0] + coef[1]
                res.k = klist[0]
                res.formula = "y = c + a(1-e^-k t)"

            if res.k is not None and res.k > 0:
                res.tau = 1.0 / res.k
                res.thalf = math.log(2) / res.k
            else:
                res.warnings.append("Fit rate constant k <= 0; tau and t1/2 are NA.")
            if boundary:
                res.warnings.append("Best k hit the search boundary; fit may be unconstrained.")

            self._mobile(res)
            res.fit_ok = True
        except Exception as e:
            res.warnings.append("Fit failed: %s" % str(e))

    def _mobile(self, res):
        if res.F0 is None:
            res.fmobile = None
            res.fimmobile = None
            res.warnings.append("F0 is NA; mobile fraction cannot be computed.")
            return
        denom = 1.0 - res.F0
        if abs(denom) < 1e-6:
            res.fmobile = None
            res.warnings.append("F0 is close to 1; mobile fraction cannot be computed.")
            return
        res.fmobile = (res.plateau - res.F0) / denom
        res.fimmobile = 1.0 - res.fmobile
        if res.fmobile < 0 or res.fmobile > 1:
            res.warnings.append(
                "Mobile fraction outside [0,1] (%.2f). Review noise or model choice." % res.fmobile)

    @classmethod
    def _quick_k(cls, res):
        """Coarse single-exponential fit on the whole recovery, returns k.

        Model: y(t) = P - A*exp(-k*t), t measured from the bleach frame.
        For a fixed k the model is linear in (P, A), so a log-spaced grid over
        k with ordinary least squares for (P, A) is fast and stable.
        Returns None when the curve does not look like a recovery.
        """
        ts, ys = [], []
        t0 = res.t[res.bf] if res.bf < len(res.t) else 0.0
        for i in range(res.bf, res.n_frames):
            v = res.norm[i]
            if not _is_nan(v):
                ts.append(res.t[i] - t0)
                ys.append(v)
        m = len(ys)
        if m < 6:
            return None
        nn = float(m)
        sy = sum(ys)
        var = sum((v - sy / nn) ** 2 for v in ys)
        if var <= 0:
            return None
        kmin, kmax, steps = 1e-4, 5.0, 48
        best = None
        for gi in range(steps):
            k = kmin * (kmax / kmin) ** (gi / float(steps - 1))
            xs = [math.exp(-k * t) for t in ts]
            sx = sum(xs)
            sxx = sum(x * x for x in xs)
            sxy = sum(xs[i] * ys[i] for i in range(m))
            den = nn * sxx - sx * sx
            if abs(den) < 1e-12:
                continue
            a = (nn * sxy - sx * sy) / den
            p = (sy - a * sx) / nn
            sse = 0.0
            for i in range(m):
                r = ys[i] - (p + a * xs[i])
                sse += r * r
            if best is None or sse < best[0]:
                best = (sse, k, a)
        if best is None:
            return None
        sse, k, a = best
        r2 = 1.0 - sse / var
        if r2 < 0.7 or a >= 0:
            return None
        return k

    @classmethod
    def _suggest_end(cls, res):
        """Frame where the recovery curve has effectively reached its plateau.

        1) Model driven: fit a single exponential to the whole recovery and
           use t98 = ln(50)/k, i.e. the time to reach 98% of the asymptote.
           Noise on individual frames cannot disturb this estimate.
        2) Fallback (curve not exponential, e.g. no clear recovery): smoothed
           plateau test - from which frame on does the rest of the curve stay
           within tolerance of the final level.
        """
        # ---- 1) model based ----
        k = cls._quick_k(res)
        if k and k > 0:
            dt = res.dt if res.dt and res.dt > 0 else 1.0
            frames = int(math.ceil((math.log(50.0) / k) / dt))
            end = res.bf + frames
            if end >= res.n_frames:
                return res.n_frames      # not plateaued yet within the movie
            return max(res.bf + 3, end)

        # ---- 2) fallback: smoothed plateau test ----
        ys = [res.norm[i] for i in range(res.bf, res.n_frames)
              if not _is_nan(res.norm[i])]
        m = len(ys)
        if m < 6:
            return res.n_frames
        sm = []
        for i in range(m):
            a = max(0, i - 1)
            b = min(m, i + 2)
            sm.append(sum(ys[a:b]) / float(b - a))
        rng = max(1e-9, max(sm) - min(sm))
        tol = max(cls.PLATEAU_TOL * rng, 0.02)
        tail_n = max(3, int(round(m * 0.15)))
        plateau = sum(sm[-tail_n:]) / float(tail_n)
        start = None
        for j in range(0, max(1, m - tail_n)):
            ok = True
            for v in sm[j:]:
                if abs(v - plateau) > tol:
                    ok = False
                    break
            if ok:
                start = j
                break
        if start is None:
            return res.n_frames
        return min(res.n_frames, res.bf + start)

    def _record_audit(self, res):
        rec = {
            "time": res.run_time, "image": res.title, "channel": res.channel,
            "dt": res.dt, "dt_source": res.dt_source,
            "time_unit": res.time_unit,
            "pre_frames": res.pre_frames_input, "baseline": res.baseline_input,
            "model": res.model_input, "auto_bf": res.auto_bf,
            "bleach_frame": res.bf + 1, "fit_end": res.fit_end,
            "reg": res.reg_done, "has_ref": res.has_ref, "has_bg": res.has_bg,
            "k": res.k, "tau": res.tau, "t12": res.thalf, "plateau": res.plateau,
            "F0": res.F0, "mobile": res.fmobile, "r2": res.r2,
            "converged": res.converged, "refit_count": res.refit_count,
            "last_refit_time": res.last_refit_time,
            "warnings": " | ".join(res.warnings),
        }
        self.audit.append(rec)

    _FIT_FIELDS = ("k", "tau", "thalf", "plateau", "fmobile", "fimmobile", "r2",
                   "fit_ok", "k1", "k2", "tau1", "tau2", "amp1", "amp2",
                   "frac_fast", "frac_slow", "fit_coeffs", "fit_klist",
                   "converged", "formula")

    def _snapshot(self, res):
        snap = {}
        for f in self._FIT_FIELDS:
            v = getattr(res, f)
            snap[f] = list(v) if isinstance(v, list) else v
        snap["fit_x"] = list(res.fit_x)
        snap["fit_y"] = list(res.fit_y)
        snap["params"] = list(res.params)
        snap["fit_end"] = res.fit_end
        return snap

    def _restore(self, res, snap):
        for f in self._FIT_FIELDS:
            setattr(res, f, snap[f])
        res.fit_x = list(snap["fit_x"])
        res.fit_y = list(snap["fit_y"])
        res.params = list(snap["params"])
        res.fit_end = snap["fit_end"]

    def refit(self, res, end_frame, model):
        end_frame = max(res.bf + 3, min(res.n_frames, int(end_frame)))
        snap = self._snapshot(res)
        res.warnings = list(res.base_warnings)
        self._fit(res, model, end_frame)
        if not res.fit_ok and snap["fit_ok"]:
            self._restore(res, snap)
        else:
            res.refit_count += 1
            res.last_refit_time = SimpleDateFormat("yyyy-MM-dd HH:mm:ss").format(Date())
        return res

    def fill_table(self, res):
        rt = ResultsTable()
        t_col = "Time(%s)" % (res.time_unit or "s")
        for i in range(res.n_frames):
            rt.incrementCounter()
            rt.addValue("Frame", i + 1)
            rt.addValue(t_col, res.t[i])
            rt.addValue("I_roi", res.I_roi[i])
            rt.addValue("I_ref", res.I_ref[i])
            rt.addValue("I_bg", res.I_bg[i])
            rt.addValue("B_corr", res.B[i])
            rt.addValue("N_corr", res.N[i])
            rt.addValue("Norm", res.norm[i])
            if i < len(res.roi_x):
                rt.addValue("roi_x", res.roi_x[i])
                rt.addValue("roi_y", res.roi_y[i])
                rt.addValue("roi_w", res.roi_w[i])
                rt.addValue("roi_h", res.roi_h[i])
                rt.addValue("roi_keyframe", res.roi_keyframe[i])
        rt.show("FRAP_" + res.title)

    def export_csv(self, res, base_path):
        if base_path.lower().endswith(".csv"):
            curve_path = base_path
        else:
            curve_path = base_path + ".csv"
        summary_path = curve_path[:-4] + "_summary.csv"
        audit_path = curve_path[:-4] + "_audit.csv"

        def _num(v, fmt):
            if v is None or _is_nan(v):
                return "NA"
            return fmt % v

        unit = res.time_unit or "s"
        lines = ["Frame,Time(%s),I_roi,I_ref,I_bg,B_corr,N_corr,Norm,roi_x,roi_y,roi_w,roi_h,roi_keyframe\n" % unit]
        for i in range(res.n_frames):
            key = res.roi_keyframe[i] if i < len(res.roi_keyframe) else ""
            lines.append("%d,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s\n" % (
                i + 1,
                _num(res.t[i], "%.4f"),
                _num(res.I_roi[i], "%.4f"),
                _num(res.I_ref[i], "%.4f"),
                _num(res.I_bg[i], "%.4f"),
                _num(res.B[i], "%.4f"),
                _num(res.N[i], "%.4f"),
                _num(res.norm[i], "%.4f"),
                _num(res.roi_x[i], "%.3f") if i < len(res.roi_x) else "NA",
                _num(res.roi_y[i], "%.3f") if i < len(res.roi_y) else "NA",
                _num(res.roi_w[i], "%.3f") if i < len(res.roi_w) else "NA",
                _num(res.roi_h[i], "%.3f") if i < len(res.roi_h) else "NA",
                str(key),
            ))

        def _write(path, text):
            f = open(path, "w")
            try:
                f.writelines(text)
            finally:
                f.close()

        _write(curve_path, lines)

        warn = " | ".join(res.warnings)
        recovery = res.fmobile * 100 if (res.fmobile is not None and not _is_nan(res.fmobile)) else None
        srow = ",".join([
            _csv_escape(res.title), str(res.channel), "%.4g" % res.dt,
            _csv_escape(unit), str(res.bf + 1), str(res.pre_used), str(res.fit_end),
            _csv_escape(res.model),
            _num(res.k, "%.6g"), _num(res.tau, "%.6g"), _num(res.thalf, "%.6g"),
            _num(res.plateau, "%.6g"), _num(res.F0, "%.6g"),
            _num(res.fmobile, "%.6g"), _num(recovery, "%.6g"),
            _num(res.fimmobile, "%.6g"), _num(res.r2, "%.6g"),
            "yes" if res.reg_done else "no",
            "yes" if res.has_ref else "no", "yes" if res.has_bg else "no",
            "yes" if res.converged else "no",
            _num(res.k1, "%.6g"), _num(res.k2, "%.6g"),
            _num(res.tau1, "%.6g"), _num(res.tau2, "%.6g"),
            _num(res.frac_fast, "%.6g"), _num(res.frac_slow, "%.6g"),
            _csv_escape(warn),
        ])
        sheader = ("Image,Channel,Frame_interval_s,Time_unit,Bleach_frame,Pre_frames,Fit_end,"
                   "Model,k_s-1,tau_s,t12_s,Plateau,F0_norm,Mobile_fraction,"
                   "Recovery_pct,Immobile_fraction,R2,Registration,Has_ref,Has_bg,"
                   "Converged,k1,k2,tau1,tau2,Frac_fast,Frac_slow,Warnings\n")
        _write(summary_path, [sheader, srow + "\n"])

        ahead = ("Time,Image,Channel,dt,Time_unit,dt_source,Pre_frames,Baseline,Model,Auto_bf,"
                 "Bleach_frame,Fit_end,Registration,Has_ref,Has_bg,k,tau,t12,"
                 "Plateau,F0,Mobile,R2,Converged,Refit_count,Last_refit,Warnings\n")
        arows = []
        for r in self.audit:
            arows.append(",".join([
                _csv_escape(r["time"]), _csv_escape(r["image"]), str(r["channel"]),
                "%.4g" % r["dt"], _csv_escape(r.get("time_unit", "s")), r["dt_source"],
                str(r["pre_frames"]), str(r["baseline"]), _csv_escape(r["model"]),
                "yes" if r["auto_bf"] else "no",
                str(r["bleach_frame"]), str(r["fit_end"]),
                "yes" if r["reg"] else "no",
                "yes" if r["has_ref"] else "no", "yes" if r["has_bg"] else "no",
                _num(r["k"], "%.6g"), _num(r["tau"], "%.6g"), _num(r["t12"], "%.6g"),
                _num(r["plateau"], "%.6g"), _num(r["F0"], "%.6g"),
                _num(r["mobile"], "%.6g"), _num(r["r2"], "%.6g"),
                "yes" if r["converged"] else "no",
                str(r.get("refit_count", 0)),
                _csv_escape(r.get("last_refit_time", "")),
                _csv_escape(r["warnings"]),
            ]) + "\n")
        _write(audit_path, [ahead] + arows)
        return curve_path, summary_path, audit_path

# GUI

class _Listener(ActionListener):
    def __init__(self, cb):
        self.cb = cb

    def actionPerformed(self, e):
        self.cb()

class _AnalyzeWorker(Thread):
    def __init__(self, gui, params, roi_map, manual_keyframes=None):
        Thread.__init__(self)
        self.gui = gui
        self.params = params
        self.roi_map = roi_map
        self.manual_keyframes = manual_keyframes
        self.phase_callback = gui.phase_callback
        self.res = None
        self.error = None

    def run(self):
        try:
            self.res = self.gui.analyzer.run(
                *(list(self.params) + [self.roi_map, self.phase_callback,
                                       self.manual_keyframes]))
        except Exception as e:
            self.error = e
        SwingUtilities.invokeLater(_FinishRunnable(self.gui, self.res, self.error))

class _FinishRunnable(Runnable):
    def __init__(self, gui, res, error):
        self.gui = gui
        self.res = res
        self.error = error

    def run(self):
        self.gui._analyze_done(self.res, self.error)

class _PhaseRunnable(Runnable):
    def __init__(self, gui, phase):
        self.gui = gui
        self.phase = phase

    def run(self):
        self.gui._apply_phase(self.phase)

class _CreditsWatcher(Runnable):
    def __init__(self, analyzer):
        self.analyzer = analyzer

    def run(self):
        self.analyzer._credits_loop()

class _SliderListener(ChangeListener):
    def __init__(self, cb):
        self.cb = cb

    def stateChanged(self, e):
        self.cb()

class FrapGui(object):

    def __init__(self):
        if _FRAP_GUI:
            try:
                old = _FRAP_GUI[0]
                if old.dyn_timer is not None:
                    old.dyn_timer.stop()
                if old.dyn_frame is not None:
                    old.dyn_frame.dispose()
                if old.frame is not None:
                    old.frame.dispose()
            except Exception:
                pass
        _FRAP_GUI[:] = [self]
        self.analyzer = FrapAnalyzer()
        self.result = None
        self._current_model = "offset"
        self.roi_slots = {"bleach": None, "ref": None, "bg": None}
        self.manual_follow = False
        self.manual_keyframes = {"bleach": [], "ref": [], "bg": []}
        self.dyn_frame = None
        self.dyn_panel = None
        self.dyn_slider = None
        self.dyn_param = None
        self.dyn_end_label = None
        self.dyn_timer = None
        self.center_panel = None
        self._busy = False
        self.btn_analyze = None
        self.btn_export = None
        self.btn_export_figure = None
        self.progress_bar = None
        self.progress_label = None
        self._build()
        self.frame.pack()
        self.frame.setLocationRelativeTo(None)
        self.frame.setVisible(True)

    def _build(self):
        self.frame = JFrame("FRAP GUI Analyzer")
        self.frame.setDefaultCloseOperation(JFrame.DISPOSE_ON_CLOSE)

        imp = WindowManager.getCurrentImage()
        nch = imp.getNChannels() if imp else 1
        cal = imp.getCalibration() if imp else None
        meta_dt = FrapAnalyzer._metadata_dt(imp, cal) if imp is not None else None
        dt0 = meta_dt if meta_dt is not None else 1.0

        roiPanel = JPanel(GridLayout(0, 6, 4, 4))
        roiPanel.setBorder(BorderFactory.createTitledBorder(
            "ROI roles (draw in toolbar, then Assign; Manual = pin position at this frame)"))
        roiPanel.add(JLabel("Role"))
        roiPanel.add(JLabel("Status"))
        roiPanel.add(JLabel("Assign"))
        roiPanel.add(JLabel("Show"))
        roiPanel.add(JLabel("Clear"))
        roiPanel.add(JLabel("Manual"))
        self.roi_status = {}
        self.roi_manual_btns = {}
        self.roi_rows = [
            ("bleach", "Bleach *", Color.RED),
            ("ref", "Reference", Color.GREEN),
            ("bg", "Background", Color.BLUE),
        ]
        for role, label, color in self.roi_rows:
            roiPanel.add(JLabel(label))
            st = JLabel("none")
            self.roi_status[role] = st
            roiPanel.add(st)
            bA = JButton("Assign")
            bA.addActionListener(_Listener(lambda r=role: self._assign_roi(r)))
            bS = JButton("Show")
            bS.addActionListener(_Listener(lambda r=role: self._show_roi(r)))
            bC = JButton("Clear")
            bC.addActionListener(_Listener(lambda r=role: self._clear_roi(r)))
            bM = JButton("Set pos")
            bM.addActionListener(_Listener(lambda r=role: self._set_manual_keyframe(r)))
            self.roi_manual_btns[role] = bM
            roiPanel.add(bA)
            roiPanel.add(bS)
            roiPanel.add(bC)
            roiPanel.add(bM)

        reloadPanel = JPanel(FlowLayout(FlowLayout.LEFT, 2, 0))
        bReload = JButton("Reload from RoiManager")
        bReload.addActionListener(_Listener(self._reload_rois))
        reloadPanel.add(bReload)

        followPanel = JPanel(FlowLayout(FlowLayout.LEFT, 4, 0))
        self.followCheck = JCheckBox("Manual ROI follow", True)
        self.followCheck.addActionListener(_Listener(self._toggle_manual_follow))
        self.btn_clear_keys = JButton("Clear all manual positions")
        self.btn_clear_keys.addActionListener(_Listener(self._clear_manual_keyframes))
        self.key_status = JLabel("no manual positions")
        followPanel.add(self.followCheck)
        followPanel.add(self.btn_clear_keys)
        followPanel.add(self.key_status)

        roiBox = JPanel(BorderLayout(4, 4))
        roiBox.add(roiPanel, BorderLayout.CENTER)
        bottomPanel = JPanel(GridLayout(0, 1, 2, 2))
        bottomPanel.add(reloadPanel)
        bottomPanel.add(followPanel)
        roiBox.add(bottomPanel, BorderLayout.SOUTH)

        left = JPanel(GridLayout(0, 2, 6, 6))
        left.setBorder(BorderFactory.createEmptyBorder(10, 10, 10, 10))

        left.add(JLabel("Channel:"))
        self.channelCombo = JComboBox()
        for c in range(1, nch + 1):
            self.channelCombo.addItem(str(c))
        left.add(self.channelCombo)

        left.add(JLabel("Frame interval dt (s/frame):"))
        self.dtField = JTextField(str(dt0), 8)
        left.add(self.dtField)

        left.add(JLabel("Pre-bleach frames (0=all before bleach):"))
        self.preSpinner = JSpinner(SpinnerNumberModel(0, 0, 50, 1))
        left.add(self.preSpinner)

        left.add(JLabel("Fit end frame (1-based, blank=suggested):"))
        self.recField = JTextField("", 8)
        left.add(self.recField)

        left.add(JLabel("Baseline frames (F0):"))
        self.baselineSpinner = JSpinner(SpinnerNumberModel(1, 1, 50, 1))
        left.add(self.baselineSpinner)

        left.add(JLabel("Fit model:"))
        modelPanel = JPanel(FlowLayout(FlowLayout.LEFT, 4, 0))
        self.radOffset = JRadioButton("Offset plateau", True)
        self.radNoOffset = JRadioButton("No offset", False)
        self.radDouble = JRadioButton("Double exp", False)
        bg = ButtonGroup()
        bg.add(self.radOffset)
        bg.add(self.radNoOffset)
        bg.add(self.radDouble)
        modelPanel.add(self.radOffset)
        modelPanel.add(self.radNoOffset)
        modelPanel.add(self.radDouble)
        left.add(modelPanel)

        left.add(JLabel("Auto detect bleach frame:"))
        self.autoCheck = JCheckBox("", True)
        left.add(self.autoCheck)

        left.add(JLabel("Manual bleach frame (1-based):"))
        self.manualField = JTextField("2", 8)
        self.manualField.setEnabled(False)
        left.add(self.manualField)
        self.autoCheck.addActionListener(_Listener(self._toggle_manual))

        left.add(JLabel("Drift correction:"))
        self.regCheck = JCheckBox("Run StackReg on this channel", False)
        left.add(self.regCheck)

        left.add(JLabel(""))
        left.add(JLabel("StackReg popup: pick Transformation, click OK."))

        self.textarea = JTextArea(18, 34)
        self.textarea.setEditable(False)
        self.textarea.setLineWrap(True)
        self.textarea.setWrapStyleWord(True)
        self.textarea.setBackground(Color.WHITE)
        self.textarea.setForeground(Color.BLACK)
        self.textarea.setOpaque(True)
        self.textarea.setText(
            "Configure ROI and parameters, then click Analyze.\n"
            "Results will appear here."
        )
        right = JScrollPane(self.textarea)
        right.setBackground(Color.WHITE)
        right.getViewport().setBackground(Color.WHITE)
        right.setBorder(BorderFactory.createCompoundBorder(
            BorderFactory.createEmptyBorder(10, 0, 10, 10),
            BorderFactory.createLineBorder(Color.LIGHT_GRAY, 1)
        ))
        right.setPreferredSize(Dimension(430, 430))
        right.setMinimumSize(Dimension(360, 360))

        btnPanel = JPanel(FlowLayout(FlowLayout.CENTER, 6, 6))
        self.btn_analyze = JButton("Analyze")
        self.btn_analyze.addActionListener(_Listener(self.on_analyze))
        self.btn_export = JButton("Export CSV")
        self.btn_export.addActionListener(_Listener(self.on_export))
        self.btn_export_figure = JButton("Export Figure")
        self.btn_export_figure.addActionListener(_Listener(self.on_export_figure))
        btnClear = JButton("Clear")
        btnClear.addActionListener(_Listener(self.on_clear))
        btnHelp = JButton("Help")
        btnHelp.addActionListener(_Listener(self.on_help))
        btnPanel.add(self.btn_analyze)
        btnPanel.add(self.btn_export)
        btnPanel.add(self.btn_export_figure)
        btnPanel.add(btnClear)
        btnPanel.add(btnHelp)

        self.progress_label = JLabel(" ")
        self.progress_bar = JProgressBar()
        self.progress_bar.setIndeterminate(True)
        self.progress_bar.setVisible(False)
        progPanel = JPanel(BorderLayout(6, 4))
        progPanel.setBorder(BorderFactory.createEmptyBorder(0, 10, 10, 10))
        progPanel.add(self.progress_label, BorderLayout.NORTH)
        progPanel.add(self.progress_bar, BorderLayout.CENTER)
        self.prog_panel = progPanel

        leftCol = JPanel(BorderLayout(6, 6))
        leftCol.add(roiBox, BorderLayout.NORTH)
        leftCol.add(left, BorderLayout.CENTER)

        south = JPanel(BorderLayout(0, 0))
        south.add(btnPanel, BorderLayout.NORTH)
        south.add(progPanel, BorderLayout.SOUTH)

        root = JPanel(BorderLayout(8, 8))
        root.setBackground(Color.WHITE)
        leftCol.setBackground(Color.WHITE)
        left.setBackground(Color.WHITE)
        roiBox.setBackground(Color.WHITE)
        root.add(leftCol, BorderLayout.WEST)
        root.add(right, BorderLayout.CENTER)
        root.add(south, BorderLayout.SOUTH)
        self.frame.getContentPane().add(root)
        self.frame.setMinimumSize(Dimension(1050, 720))
        self.frame.pack()
        self.frame.setSize(1180, 760)
        self._reload_rois()

    def _toggle_manual(self):
        self.manualField.setEnabled(not self.autoCheck.isSelected())

    def _toggle_manual_follow(self):
        self.manual_follow = self.followCheck.isSelected()
        for b in self.roi_manual_btns.values():
            b.setEnabled(self.manual_follow)
        self.btn_clear_keys.setEnabled(self.manual_follow)

    def _current_frame_1based(self):
        imp = WindowManager.getCurrentImage()
        if imp is None:
            return None
        try:
            return int(imp.getCurrentSlice())
        except Exception:
            return 1

    def _set_manual_keyframe(self, role):
        if not self.followCheck.isSelected():
            JOptionPane.showMessageDialog(
                self.frame,
                "Tick 'Manual ROI follow' first.",
                "Manual ROI", JOptionPane.WARNING_MESSAGE)
            return
        imp = WindowManager.getCurrentImage()
        if imp is None:
            JOptionPane.showMessageDialog(self.frame, "No active image window.",
                                          "Manual ROI", JOptionPane.WARNING_MESSAGE)
            return
        roi = imp.getRoi()
        if roi is None:
            JOptionPane.showMessageDialog(
                self.frame,
                "Select the %s ROI on the image (move it to the target), then "
                "click Set pos." % self._roi_tag(role),
                "Manual ROI", JOptionPane.WARNING_MESSAGE)
            return
        if self.roi_slots.get(role) is None:
            JOptionPane.showMessageDialog(
                self.frame,
                "Assign the %s ROI first, so frames before the first manual "
                "position still have a ROI." % self._roi_tag(role),
                "Manual ROI", JOptionPane.WARNING_MESSAGE)
            return
        frame1 = self._current_frame_1based()
        if frame1 is None:
            return
        b = roi.getBounds()
        item = {
            "frame": frame1 - 1,
            "x": float(b.x),
            "y": float(b.y),
            "w": float(b.width),
            "h": float(b.height),
        }
        seq = self.manual_keyframes.get(role, [])
        seq = [k for k in seq if int(k.get("frame", -1)) != item["frame"]]
        seq.append(item)
        seq.sort(key=lambda k: int(k["frame"]))
        self.manual_keyframes[role] = seq
        self._refresh_key_status()

    def _clear_manual_keyframes(self):
        for role in ("bleach", "ref", "bg"):
            self.manual_keyframes[role] = []
        self._refresh_key_status()

    def _refresh_key_status(self):
        if hasattr(self, "key_status"):
            parts = []
            for role in ("bleach", "ref", "bg"):
                nk = len(self.manual_keyframes.get(role, []))
                parts.append("%s:%d" % (self._roi_tag(role), nk))
            total = sum(len(self.manual_keyframes.get(r, []))
                        for r in ("bleach", "ref", "bg"))
            if total == 0:
                self.key_status.setText("no manual positions")
            else:
                self.key_status.setText("manual positions  " + "  ".join(parts))
        self._refresh_roi_status()

    def _read_params(self):
        channel = int(str(self.channelCombo.getSelectedItem()))
        try:
            dt_override = float(self.dtField.getText().strip())
        except ValueError:
            raise RuntimeError("Frame interval must be a number.")

        pre_frames = int(self.preSpinner.getValue())

        fit_end = None
        if self.recField.getText().strip():
            try:
                fit_end = int(self.recField.getText().strip())
            except ValueError:
                raise RuntimeError("Fit end frame must be an integer.")

        baseline = int(self.baselineSpinner.getValue())

        if self.radDouble.isSelected():
            model = "double"
        elif self.radNoOffset.isSelected():
            model = "nooffset"
        else:
            model = "offset"
        auto_bf = self.autoCheck.isSelected()

        manual_bf = 0
        if not auto_bf:
            try:
                manual_bf = int(self.manualField.getText().strip()) - 1
            except ValueError:
                raise RuntimeError("Manual bleach frame must be an integer.")

        do_reg = self.regCheck.isSelected()
        return (channel, dt_override, baseline, model, auto_bf, manual_bf,
                pre_frames, fit_end, do_reg)

    def _roi_color(self, role):
        return {"bleach": Color.RED, "ref": Color.GREEN, "bg": Color.BLUE}[role]

    def _roi_tag(self, role):
        return {"bleach": "Bleach", "ref": "Ref", "bg": "BG"}[role]

    def _role_name(self, role):
        return "FRAP_" + self._roi_tag(role)

    def _find_named(self, rm, name):
        if rm is None:
            return None
        for i in range(rm.getCount()):
            if rm.getName(i) == name:
                return i
        return None

    def _delete_named(self, rm, name):
        if rm is None:
            return
        survivors = []
        for i in range(rm.getCount()):
            r = rm.getRoi(i)
            nm = rm.getName(i)
            if nm != name:
                survivors.append((r, nm))
        try:
            rm.reset()
            for r, nm in survivors:
                rm.addRoi(r)
                if nm:
                    rm.rename(rm.getCount() - 1, nm)
        except Exception as e:
            IJ.log("FRAP: ROI rebuild failed: " + str(e))

    def _assign_roi(self, role):
        imp = WindowManager.getCurrentImage()
        if imp is None:
            JOptionPane.showMessageDialog(self.frame, "No active image window.",
                                          "ROI", JOptionPane.WARNING_MESSAGE)
            return
        roi = imp.getRoi()
        if roi is None:
            JOptionPane.showMessageDialog(
                self.frame,
                "Draw an ROI on the active image with the toolbar, then click Assign.",
                "ROI", JOptionPane.WARNING_MESSAGE)
            return
        rm = RoiManager.getInstance()
        if rm is None:
            RoiManager()
            rm = RoiManager.getInstance()
        name = self._role_name(role)
        self._delete_named(rm, name)
        roi.setColor(self._roi_color(role))
        rm.addRoi(roi)
        rm.rename(rm.getCount() - 1, name)
        # A fresh assignment invalidates any manual positions recorded for it
        self.manual_keyframes[role] = []
        self._reload_rois()
        self._refresh_key_status()

    def _show_roi(self, role):
        slot = self.roi_slots[role]
        if slot is None:
            JOptionPane.showMessageDialog(self.frame, "No ROI assigned for this role.",
                                          "ROI", JOptionPane.INFORMATION_MESSAGE)
            return
        roi = slot["roi"]
        if roi is not None:
            roi.setColor(self._roi_color(role))
        rm = RoiManager.getInstance()
        if rm is not None:
            idx = self._find_named(rm, self._role_name(role))
            if idx is not None:
                rm.select(idx)
        imp = WindowManager.getCurrentImage()
        if imp is not None:
            if roi is not None:
                imp.setRoi(roi)
            imp.show()
            IJ.selectWindow(imp.getTitle())

    def _clear_roi(self, role):
        rm = RoiManager.getInstance()
        self._delete_named(rm, self._role_name(role))
        imp = WindowManager.getCurrentImage()
        if imp is not None:
            imp.deleteRoi()
            imp.updateImage()
        if rm is not None:
            try:
                rm.updateShowAll()
            except Exception:
                pass
        self.roi_slots[role] = None
        self.manual_keyframes[role] = []
        self._reload_rois()
        self._refresh_key_status()

    def _reload_rois(self, event=None):
        self.roi_slots = {"bleach": None, "ref": None, "bg": None}
        rm = RoiManager.getInstance()
        if rm is not None:
            by_name = {}
            for i in range(rm.getCount()):
                by_name[rm.getName(i)] = i
            for role in ("bleach", "ref", "bg"):
                key = "FRAP_" + self._roi_tag(role)
                if key in by_name:
                    self.roi_slots[role] = {"roi": rm.getRoi(by_name[key]),
                                            "idx": by_name[key]}
            any_named = any(self.roi_slots[r] is not None for r in
                            ("bleach", "ref", "bg"))
            if not any_named:
                count = rm.getCount()
                if count >= 1:
                    self.roi_slots["bleach"] = {"roi": rm.getRoi(0), "idx": 0}
                if count >= 2:
                    self.roi_slots["ref"] = {"roi": rm.getRoi(1), "idx": 1}
                if count >= 3:
                    self.roi_slots["bg"] = {"roi": rm.getRoi(2), "idx": 2}
        self._refresh_roi_status()

    def _refresh_roi_status(self):
        if not hasattr(self, "roi_status"):
            return
        for role, status in self.roi_status.items():
            slot = self.roi_slots[role]
            nk = len(self.manual_keyframes.get(role, [])) \
                if hasattr(self, "manual_keyframes") else 0
            ktxt = ("  [%d kf]" % nk) if nk > 0 else ""
            if slot is not None:
                roi = slot["roi"]
                label = "set"
                try:
                    b = roi.getBounds()
                    label = "set %dx%d" % (b.width, b.height)
                except Exception:
                    pass
                status.setText(label + ktxt)
                status.setForeground(self._roi_color(role))
            else:
                status.setText(("missing" if role == "bleach" else "none") + ktxt)
                status.setForeground(Color.RED if role == "bleach" else Color.GRAY)

    def _set_busy(self, busy, msg=" "):
        self._busy = busy
        self.prog_panel.setVisible(busy)
        self.progress_bar.setVisible(busy)
        self.progress_label.setText(msg)
        if self.btn_analyze is not None:
            self.btn_analyze.setEnabled(not busy)
        if self.btn_export is not None:
            self.btn_export.setEnabled(not busy)
        if self.btn_export_figure is not None:
            self.btn_export_figure.setEnabled(not busy)
        self.frame.validate()
        self.frame.repaint()

    def phase_callback(self, phase):
        SwingUtilities.invokeLater(_PhaseRunnable(self, phase))

    def _apply_phase(self, phase):
        if phase == "registration":
            self.progress_label.setText(
                "Waiting for StackReg: pick transformation, click OK.")
        else:
            self.progress_label.setText(
                "Working: analyzing stack, please wait...")

    def on_analyze(self):
        if self._busy:
            return
        try:
            params = self._read_params()
        except Exception as e:
            JOptionPane.showMessageDialog(self.frame, str(e),
                                          "Parameter error",
                                          JOptionPane.ERROR_MESSAGE)
            return
        self._current_model = params[3]
        roi_map = {k: (v["roi"] if v else None)
                   for k, v in self.roi_slots.items()}
        keyframes = None
        if self.followCheck.isSelected():
            keyframes = dict((k, list(v)) for k, v in self.manual_keyframes.items())
        if params[8]:
            self._set_busy(True, "Waiting for StackReg: pick transformation, click OK.")
        else:
            self._set_busy(True, "Working: analyzing stack, please wait...")
        _AnalyzeWorker(self, params, roi_map, keyframes).start()

    def _analyze_done(self, res, error):
        try:
            if error is not None:
                kept = ("\nPrevious successful result is retained."
                        if self.result is not None else "")
                JOptionPane.showMessageDialog(
                    self.frame,
                    "Analysis failed.%s\n%s" % (kept, str(error)),
                    "FRAP analysis error", JOptionPane.ERROR_MESSAGE)
                return
            self.result = res
            self._render(res)
            if res.reg_requested and not res.reg_done:
                JOptionPane.showMessageDialog(
                    self.frame,
                    "Drift correction was requested, but StackReg appears to "
                    "have left the stack unchanged. Possible reasons: the "
                    "dialog was cancelled, or there was almost no motion to "
                    "align. Results are computed on the unregistered stack.",
                    "Registration not applied", JOptionPane.WARNING_MESSAGE)
            self.analyzer.fill_table(res)
            self._open_dynamic(res)
        finally:
            self._set_busy(False, " ")

    # ---- dynamic fit window (with debounced slider refit) ----
    def _open_dynamic(self, res):
        if self.dyn_timer is not None:
            self.dyn_timer.stop()
            self.dyn_timer = None
        if self.dyn_frame is not None:
            self.dyn_frame.dispose()
        self.dyn_frame = JFrame("FRAP dynamic fit")
        self.dyn_frame.setDefaultCloseOperation(JFrame.DISPOSE_ON_CLOSE)
        self.dyn_param = JLabel(" ")
        self.dyn_param.setBorder(BorderFactory.createEmptyBorder(6, 10, 6, 10))
        self.center_panel = JPanel(BorderLayout())

        lo = res.bf + 3
        hi = res.n_frames
        if lo > hi:
            lo = hi
        start = min(max(res.fit_end, lo), hi)
        self.dyn_slider = JSlider(lo, hi, start)
        self.dyn_slider.setMajorTickSpacing(max(1, (hi - lo) // 6))
        self.dyn_slider.setMinorTickSpacing(1)
        self.dyn_slider.setPaintTicks(True)
        self.dyn_slider.setPaintLabels(False)
        self.dyn_end_label = JLabel("Fit end frame: %d" % start)
        south = JPanel(FlowLayout(FlowLayout.LEFT, 10, 5))
        south.add(self.dyn_slider)
        south.add(self.dyn_end_label)
        south.setPreferredSize(Dimension(640, 48))

        self.dyn_timer = Timer(120, _Listener(self._commit_slider_refit))
        self.dyn_timer.setRepeats(False)
        self.dyn_slider.addChangeListener(_SliderListener(self._on_slider))

        self.dyn_frame.getContentPane().add(self.dyn_param, BorderLayout.NORTH)
        self.dyn_frame.getContentPane().add(self.center_panel, BorderLayout.CENTER)
        self.dyn_frame.getContentPane().add(south, BorderLayout.SOUTH)
        self.dyn_frame.setSize(760, 540)
        self.dyn_frame.setLocationRelativeTo(self.frame)
        self.dyn_panel = None
        self._refresh_dyn()
        self.dyn_frame.setVisible(True)

    def _on_slider(self):
        if self.result is None or self.dyn_slider is None:
            return
        val = self.dyn_slider.getValue()
        if self.dyn_end_label is not None:
            self.dyn_end_label.setText("Fit end frame: %d" % val)
        if self.dyn_slider.getValueIsAdjusting():
            if self.dyn_timer is not None:
                self.dyn_timer.restart()
            return
        if self.dyn_timer is not None:
            self.dyn_timer.stop()
        self._commit_slider_refit()

    def _commit_slider_refit(self):
        if self.result is None or self.dyn_slider is None:
            return
        try:
            self.analyzer.refit(self.result, self.dyn_slider.getValue(),
                                self._current_model)
            self._refresh_dyn()
            self._render(self.result)
        except Exception as e:
            JOptionPane.showMessageDialog(self.dyn_frame, str(e),
                                          "Refit error", JOptionPane.ERROR_MESSAGE)

    def _refresh_dyn(self):
        res = self.result
        new_panel = _PlotPanel(res)
        if self.dyn_panel is not None:
            self.center_panel.remove(self.dyn_panel)
        self.dyn_panel = new_panel
        self.center_panel.add(self.dyn_panel, BorderLayout.CENTER)
        self.dyn_param.setText(self._param_line(res))
        if self.dyn_end_label is not None:
            self.dyn_end_label.setText("Fit end frame: %d" % res.fit_end)
        self.center_panel.validate()
        self.center_panel.repaint()

    def _param_line(self, res):
        unit = res.time_unit or "s"
        parts = ["Fit end: %d/%d (suggest %d)" % (res.fit_end, res.n_frames, res.suggest_end),
                 "k=%s" % _fmt(res.k, " %s^-1" % unit),
                 "tau=%s" % _fmt(res.tau, " %s" % unit),
                 "t1/2=%s" % _fmt(res.thalf, " %s" % unit),
                 "F_inf=%s" % _fmt(res.plateau),
                 "F0=%s(fixed)" % _fmt(res.F0)]
        if res.model == "double":
            parts.append("Fast=%s Slow=%s" % (
                _fmt(res.frac_fast * 100, " %") if res.frac_fast is not None else "NA",
                _fmt(res.frac_slow * 100, " %") if res.frac_slow is not None else "NA"))
        if res.fmobile is not None:
            parts.append("Mobile fraction=%s" % _fmt(res.fmobile * 100, " %"))
        else:
            parts.append("Mobile fraction=NA")
        parts.append("Conv=%s" % ("ok" if res.converged else "boundary"))
        parts.append("R2=%s" % _fmt(res.r2))
        return "    ".join(parts)

    CFG_NAME = "FRAP_GUI_Tool.cfg"

    def _cfg_file(self):
        """Config file inside an existing, writable directory; None if unavailable."""
        candidates = []
        try:
            here = __file__
            if here:
                d = File(here).getParentFile()
                if d is not None:
                    candidates.append(d)
        except Exception:
            pass
        try:
            p = IJ.getDirectory("plugins")
            if p:
                candidates.append(File(p))
                candidates.append(File(p, "Analyze"))
        except Exception:
            pass
        try:
            t = System.getProperty("java.io.tmpdir")
            if t:
                candidates.append(File(t))
        except Exception:
            pass
        for d in candidates:
            try:
                if d is not None and d.isDirectory() and d.canWrite():
                    return File(d, self.CFG_NAME)
            except Exception:
                continue
        return None

    def _load_cfg(self):
        props = Properties()
        f = self._cfg_file()
        if f is not None and f.isFile():
            try:
                fis = FileInputStream(f)
                try:
                    props.load(fis)
                finally:
                    fis.close()
            except Exception:
                pass
        return props

    def _prepare_chooser(self, default_name):
        fc = JFileChooser()
        fc.setFileSelectionMode(JFileChooser.FILES_ONLY)
        last = self._last_dir()
        if last is not None:
            fc.setCurrentDirectory(last)
            fc.setSelectedFile(File(last, default_name))
        else:
            fc.setSelectedFile(File(default_name))
        return fc

    @staticmethod
    def _chosen_path(fc):
        sel = fc.getSelectedFile()
        if sel is None:
            return None
        return sel.getAbsolutePath()

    def _last_dir(self):
        """Default export folder.

        Priority: DEFAULT_EXPORT_DIR (set at the top of this file)
                  -> last used folder (cfg next to this script)
                  -> folder of the currently open image.
        """
        try:
            if DEFAULT_EXPORT_DIR and DEFAULT_EXPORT_DIR.strip():
                f = File(DEFAULT_EXPORT_DIR.strip())
                if f.isDirectory():
                    return f
        except Exception:
            pass
        try:
            d = self._load_cfg().getProperty("lastdir", "")
            if d:
                f = File(d)
                if f.isDirectory():
                    return f
        except Exception:
            pass
        try:
            imp = WindowManager.getCurrentImage()
            if imp is not None:
                fi = imp.getOriginalFileInfo()
                if fi is not None and fi.directory:
                    f = File(fi.directory)
                    if f.isDirectory():
                        return f
        except Exception:
            pass
        return None

    def _remember_dir(self, path):
        # A fixed DEFAULT_EXPORT_DIR always wins, so nothing to remember then.
        try:
            if DEFAULT_EXPORT_DIR and DEFAULT_EXPORT_DIR.strip():
                return
        except Exception:
            pass
        f = self._cfg_file()
        if f is None:
            return
        try:
            parent = File(path).getParent()
            if not parent:
                return
            props = self._load_cfg()
            props.setProperty("lastdir", parent)
            fos = FileOutputStream(f)
            try:
                props.store(fos, "FRAP GUI Tool settings")
            finally:
                fos.close()
        except Exception as e:
            IJ.log("FRAP: could not save export folder: " + str(e))

    def on_export(self):
        if self.result is None:
            JOptionPane.showMessageDialog(self.frame, "Run an analysis first.", "Note",
                                          JOptionPane.INFORMATION_MESSAGE)
            return
        image_prefix = _safe_filename(self.result.title)
        default_name = "%s_FRAP_curve.csv" % image_prefix
        fc = self._prepare_chooser(default_name)
        rv = fc.showSaveDialog(self.frame)
        path = self._chosen_path(fc)
        if rv == JFileChooser.APPROVE_OPTION and path is not None:
            try:
                cp, sp, ap = self.analyzer.export_csv(self.result, path)
                self._remember_dir(cp)
                JOptionPane.showMessageDialog(self.frame,
                                              "Saved:\n%s\n%s\n%s" % (cp, sp, ap),
                                              "Export complete", JOptionPane.INFORMATION_MESSAGE)
            except Exception as e:
                JOptionPane.showMessageDialog(self.frame, str(e), "Export error",
                                              JOptionPane.ERROR_MESSAGE)

    def on_export_figure(self):
        if self.result is None:
            JOptionPane.showMessageDialog(self.frame, "Run an analysis first.", "Note",
                                          JOptionPane.INFORMATION_MESSAGE)
            return
        res = self.result
        default_name = "%s_FRAP_figure.pdf" % _safe_filename(res.title)
        fc = self._prepare_chooser(default_name)
        rv = fc.showSaveDialog(self.frame)
        path = self._chosen_path(fc)
        if rv == JFileChooser.APPROVE_OPTION and path is not None:
            base = _figure_base(path)
            W, H = 760.0, 500.0
            scale = 2.0
            pdf_path = png_path = None
            fos_pdf = fos_png = None
            try:
                # Probe a writable stem through the PDF stream (lock fallback).
                fos_pdf, pdf_path = _open_export_stream(base + ".pdf")
                stem = pdf_path[:-4]
                png_path = stem + ".png"

                # Render the shared plot to a high-resolution buffered image.
                img = BufferedImage(int(W * scale), int(H * scale),
                                    BufferedImage.TYPE_INT_RGB)
                g2 = img.createGraphics()
                try:
                    g2.setRenderingHint(RenderingHints.KEY_ANTIALIASING,
                                        RenderingHints.VALUE_ANTIALIAS_ON)
                    g2.scale(scale, scale)
                    g2.setColor(Color.WHITE)
                    g2.fillRect(0, 0, int(W), int(H))
                    _draw_plot(g2, res, W, H)
                finally:
                    g2.dispose()

                fos_png = FileOutputStream(png_path)
                try:
                    ImageIO.write(img, "png", fos_png)
                finally:
                    fos_png.close()
                    fos_png = None

                # Vector PDF from the same drawing routine.
                try:
                    doc = Document(Rectangle(W, H))
                    writer = PdfWriter.getInstance(doc, fos_pdf)
                    doc.open()
                    g = PdfGraphics2D(writer.getDirectContent(), W, H)
                    try:
                        g.setColor(Color.WHITE)
                        g.fillRect(0, 0, int(W), int(H))
                        _draw_plot(g, res, W, H)
                    finally:
                        g.dispose()
                    doc.close()
                finally:
                    fos_pdf.close()
                    fos_pdf = None

                self._remember_dir(stem)
                if stem != base:
                    msg = ("Original file was locked by another program (close it in\n"
                           "Illustrator/Reader first to keep the original name).\n\n"
                           "Saved:\n%s\n%s" % (pdf_path, png_path))
                else:
                    msg = "Saved:\n%s\n%s" % (pdf_path, png_path)
                JOptionPane.showMessageDialog(self.frame, msg, "Export complete",
                                              JOptionPane.INFORMATION_MESSAGE)
            except Exception as e:
                hint = ("Cannot write the figure. The target file may be open in another "
                        "program (e.g. Illustrator or Adobe Reader). Close that file and "
                        "export again, or choose a new file name.\n\nDetails: ")
                JOptionPane.showMessageDialog(self.frame, hint + str(e),
                                              "Export error", JOptionPane.ERROR_MESSAGE)
            finally:
                if fos_pdf is not None:
                    try:
                        fos_pdf.close()
                    except Exception:
                        pass
                if fos_png is not None:
                    try:
                        fos_png.close()
                    except Exception:
                        pass

    def on_clear(self):
        if self.dyn_timer is not None:
            self.dyn_timer.stop()
            self.dyn_timer = None
        self.result = None
        self.textarea.setText(
            "Configure ROI and parameters, then click Analyze.\n"
            "Results will appear here."
        )
        if self.dyn_frame is not None:
            self.dyn_frame.dispose()
            self.dyn_frame = None

    def on_help(self):
        manual = "\n".join([
        "FRAP GUI Analyzer - Help",
        "",
        "Pipeline: background subtraction -> pre-bleach normalization -> reference",
        "correction -> OLS grid fit (single/double exp) -> metrics, curve, CSV/PDF+PNG.",
        "",
        "Quick start:",
        "1. Open the 2D+t FRAP stack (pre-bleach, bleach, recovery frames).",
        "2. Draw an area ROI; assign Bleach (red, required), Reference (green) and",
        "   Background (blue) optional in the ROI roles panel.",
        "3. Set channel, pre-bleach / F0 frames, model, bleach frame, fit end, dt,",
        "   optional StackReg; click Analyze. Drag the slider to refit live.",
        "",
        "ROI roles: Bleach = target area. Reference = unbleached region in the same",
        "cell (missing -> no reference correction). Background = no-signal area",
        "(missing -> background treated as 0). Area ROIs only; line/point rejected.",
        "",
        "Metrics: k = rate constant, tau = 1/k, t1/2 = ln2/k; F_inf = plateau;",
        "F0 = trough mean (fixed after first Analyze). Mobile fraction (Recovery %) =",
        "100*(F_inf-F0)/(1-F0); Recovery % is the percent form of mobile fraction.",
        "Immobile fraction = 1 - mobile fraction. R2 = fit quality; a boundary hit",
        "flag means k hit the search edge, review the k range.",
        "",
        "Exports: ResultsTable per-frame; *_curve.csv, *_summary.csv, *_audit.csv;",
        "Export Figure writes a scalable PDF and a high-resolution PNG.",
        "",
        "Notes: Z-stack without time is treated as 2D+t (warning). StackReg corrects",
        "whole-field drift only. The tool does not compute diffusion coefficient D.",
        ])
        area = JTextArea(24, 76)
        area.setEditable(False)
        area.setLineWrap(True)
        area.setWrapStyleWord(True)
        area.setText(manual)
        sp = JScrollPane(area)
        sp.setPreferredSize(Dimension(680, 460))
        JOptionPane.showMessageDialog(self.frame, sp, "FRAP GUI Help",
                                      JOptionPane.INFORMATION_MESSAGE)

    def _render(self, res):
        t = self.textarea
        t.setBackground(Color.WHITE)
        t.setForeground(Color.BLACK)
        t.setText("")
        model_label = {"offset": "EXP_RECOVERY (offset)",
                       "nooffset": "EXP_RECOVERY_NOOFFSET",
                       "double": "Double exponential (fast+slow)"}.get(res.model, res.model)
        src_label = {"manual": "manual",
                     "metadata": "metadata",
                     "default": "frame index"}.get(res.dt_source, res.dt_source)
        bf_t = res.t[res.bf] if res.t and res.bf < len(res.t) else res.bf * res.dt
        unit = res.time_unit or "s"
        lines = [
            "Image: " + res.title,
            "Frames: %d   Channel: %d   Frame interval: %.3f %s (%s)" % (
                res.n_frames, res.channel, res.dt, unit, src_label),
            "Dimensions: C=%d  Z=%d  T=%d%s" % (
                res.nch, res.nz, res.nt,
                "  time-lapse" if res.nt > 1 else "  (single time point)"),
            "Reference ROI: " + ("used (reference-corrected normalization)"
                                 if res.has_ref else "none (normalized against ROI baseline only)"),
            "Background ROI: " + ("used (background subtracted)"
                                  if res.has_bg else "none (raw intensity, no background subtraction)"),
            "Min B-corrected ROI mean: frame %s = %s" % (
                res.minB_frame if res.minB_frame is not None else "NA",
                _fmt(res.minB_value)),
            "Bleach frame: %d (t=%.2f %s)" % (res.bf + 1, bf_t, unit),
            "Fit end frame: %d / %d   (suggested: %d)" % (
                res.fit_end, res.n_frames, res.suggest_end),
            "Pre-bleach frames used: %d" % res.pre_used,
            "Bpre=%.3f  Npre=%.3f" % (res.Bpre, res.Npre),
            "Registration: " + ("done - " + res.reg_method if res.reg_done else "skipped"),
            "Model: " + model_label,
            "Formula: " + res.formula,
            "Fit convergence: " + ("converged" if res.converged
                                    else "boundary hit - review k range"),
            "k = %s" % _fmt(res.k, " %s^-1" % unit),
            "tau = %s" % _fmt(res.tau, " %s" % unit),
            "t1/2 = %s" % _fmt(res.thalf, " %s" % unit),
            "F_inf (plateau) = %s" % _fmt(res.plateau),
            "F0 (norm) = %s  (fixed; not recomputed on slider refit)" % _fmt(res.F0),
        ]
        if res.model == "double":
            lines += [
                "k1 (fast) = %s   tau1 = %s" % (_fmt(res.k1, " %s^-1" % unit), _fmt(res.tau1, " %s" % unit)),
                "k2 (slow) = %s   tau2 = %s" % (_fmt(res.k2, " %s^-1" % unit), _fmt(res.tau2, " %s" % unit)),
                "Fast fraction = %s   Slow fraction = %s" % (
                    _fmt(res.frac_fast * 100, " %") if res.frac_fast is not None else "NA",
                    _fmt(res.frac_slow * 100, " %") if res.frac_slow is not None else "NA"),
            ]
        if res.fmobile is not None:
            lines.append("Mobile fraction (Recovery %%) = %s" % _fmt(res.fmobile * 100, " %"))
        else:
            lines.append("Mobile fraction (Recovery %) = NA")
        if res.fimmobile is not None:
            lines.append("Immobile fraction = %s" % _fmt(res.fimmobile * 100, " %"))
        else:
            lines.append("Immobile fraction = NA")
        lines.append("R2 = %s" % _fmt(res.r2))
        for w in res.warnings:
            lines.append("! " + w)
        t.setText("\n".join(lines))

# Entry point

FrapGui()
# (Note: generated with AI assistance)
