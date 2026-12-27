"""Align a 2D+t stack to the first frame by translation-only normalized
cross-correlation. Fiji / Jython 2.7 / ImageJ 1.x.

Open the time stack first, then run this script. The options window stays open;
"Draw ROI" activates the rectangle tool, and "Align" runs the match. Any area
ROI works; matching scores over its bounding rectangle.
Defaults are in the block below.

Only integer xy translation is applied; no rotation or warp. The source image
is left untouched; an aligned copy is shown; the shift CSV is optional.
"""

import math
import os
from java.lang import System, Runnable
from ij import IJ, WindowManager, ImagePlus
from ij import ImageStack
from ij.gui import Toolbar

from javax.swing import (JPanel, JLabel, JComboBox, JSpinner, JCheckBox,
                         JOptionPane, JDialog, JButton, JProgressBar,
                         SwingUtilities, SpinnerNumberModel)
from java.awt import GridLayout, BorderLayout, Color, Dimension, Font
from java.awt.event import WindowAdapter
from java.util.concurrent import CountDownLatch

# ===================== Defaults =====================
# Matching uses the selected area ROI's bounding rectangle (target condensate
# or a static reference region).

# Max translation searched in each direction, pixels.
SEARCH_RADIUS = 5

# "bright": target/anchor feature is brighter than background.
# "dark":   feature is darker than background (signal inverted before matching).
POLARITY      = "bright"

# Average the first N frames as the reference (pre-bleach frames).
REF_FRAMES    = 1

EXPORT_CSV    = False

# Confidence thresholds (NCC in [-1, 1]).
# ncc1 below NCC_MIN -> weak match; peak1-peak2 below MARGIN_MIN -> ambiguous.
NCC_MIN       = 0.30
MARGIN_MIN    = 0.10
# ====================================================


def mean_std(vals):
    n = len(vals)
    m = sum(vals) / n
    var = sum((v - m) * (v - m) for v in vals) / n
    return m, math.sqrt(var)


class _FinishRunnable(Runnable):
    def __init__(self, bar, status, dlg, ok):
        self.bar = bar
        self.status = status
        self.dlg = dlg
        self.ok = ok

    def run(self):
        self.status.setText("Done." if self.ok else "Aborted.")
        self.bar.setVisible(False)
        self.bar.setIndeterminate(False)
        self.dlg.repaint()


def run_alignment(imp, opts):
    r = opts["radius"]
    polarity = opts["pol"]
    ref_frames = opts["ref"]
    export_csv = opts["csv"]

    w = imp.getWidth()
    h = imp.getHeight()
    nch = imp.getNChannels()
    nz = imp.getNSlices()
    nt = imp.getNFrames()
    n = imp.getImageStackSize()
    dim_info = "ch=%d z=%d t=%d slices=%d" % (nch, nz, nt, n)
    if nt <= 1 and nch <= 1 and n <= 1:
        IJ.error("Single 2D image, not a time stack. " + dim_info)
        return False
    if n < 2:
        IJ.error("Fewer than 2 slices; not a valid stack. " + dim_info)
        return False
    st = imp.getImageStack()

    sign = -1.0 if polarity == "dark" else 1.0

    # Anchor window: the selected area ROI's bounding rectangle, computed
    # before reading frames.
    roi = imp.getRoi()
    if roi is None:
        IJ.error("An ROI is required; draw or select one first.")
        return False
    if not roi.isArea():
        IJ.error("Select an area ROI (rectangle/oval/freehand), not a line or point.")
        return False
    b = roi.getBounds()
    bw = max(1, b.width)
    bh = max(1, b.height)
    x0, y0 = b.x, b.y
    x1, y1 = b.x + bw, b.y + bh
    if x1 - x0 < 3 or y1 - y0 < 3:
        IJ.error("Anchor region is too small; enlarge the ROI.")
        return False

    # Read region: anchor window expanded by the search radius, so every
    # candidate shift still has its source pixels available.
    rx0 = max(0, x0 - r)
    ry0 = max(0, y0 - r)
    rx1 = min(w, x1 + r)
    ry1 = min(h, y1 + r)
    frames = []
    for s in range(1, n + 1):
        ip = st.getProcessor(s)
        mat = []
        for y in range(ry0, ry1):
            mat.append([ip.getf(x, y) for x in range(rx0, rx1)])
        frames.append(mat)

    # Reference: mean of the first ref_frames frames over the anchor window.
    k = min(ref_frames, n)
    A = []
    for y in range(y0, y1):
        for x in range(x0, x1):
            v = 0.0
            for f in range(k):
                v += sign * frames[f][y - ry0][x - rx0] / k
            A.append(v)
    ma, sa = mean_std(A)
    if sa < 1e-9:
        IJ.error("Reference anchor has no contrast; pick another region.")
        return False
    npts = len(A)

    def score_shift(dx, dy, fr):
        sB = 0.0
        sB2 = 0.0
        sAB = 0.0
        i = 0
        for y in range(y0, y1):
            gy = y + dy
            if gy < ry0 or gy >= ry1:
                return -1.0
            row = fr[gy - ry0]
            for x in range(x0, x1):
                gx = x + dx
                if gx < rx0 or gx >= rx1:
                    return -1.0
                b = sign * row[gx - rx0]
                sB += b
                sB2 += b * b
                sAB += A[i] * b
                i += 1
        mb = sB / npts
        sb2 = sB2 / npts - mb * mb
        if sb2 < 1e-18:
            return -1.0
        sb = math.sqrt(sb2)
        cov = sAB / npts - ma * mb
        return cov / (sa * sb)

    # Match each frame to the reference over the search range.
    shifts = []
    for f in range(n):
        scored = []
        fr = frames[f]
        for dy in range(-r, r + 1):
            for dx in range(-r, r + 1):
                scored.append((score_shift(dx, dy, fr), dx, dy))
        scored.sort(reverse=True)
        best, bdx, bdy = scored[0]
        second = -2.0
        for sc, dx, dy in scored[1:]:
            if dx != bdx or dy != bdy:
                second = sc
                break
        margin = best - second
        weak = best < NCC_MIN
        ambiguous = margin < MARGIN_MIN
        if weak and ambiguous:
            flag = "both"
        elif weak:
            flag = "low_ncc"
        elif ambiguous:
            flag = "ambiguous"
        else:
            flag = "ok"
        shifts.append((bdx, bdy, best, second, margin, flag))

    # Build the aligned copy: duplicate each original processor and translate
    # it natively. Pixel values and the original bit depth are kept as-is;
    # pixels are not re-read into a float grid or rebuilt.
    out = ImageStack(w, h)
    dmin, dmax = imp.getDisplayRangeMin(), imp.getDisplayRangeMax()
    for f in range(n):
        bdx, bdy, _, _, _, _ = shifts[f]
        dup = st.getProcessor(f + 1).duplicate()
        dup.translate(-bdx, -bdy)
        label = st.getSliceLabel(f + 1) or ("%03d" % (f + 1))
        out.addSlice(label, dup)

    out_imp = ImagePlus(imp.getTitle() + "_aligned", out)
    out_imp.setDisplayRange(dmin, dmax)
    out_imp.show()

    if export_csv:
        fi = imp.getOriginalFileInfo()
        if fi is not None and getattr(fi, "directory", None):
            d = fi.directory
            nm = os.path.splitext(getattr(fi, "fileName", "align") or "align")[0]
        else:
            d = System.getProperty("java.io.tmpdir")
            nm = "align"
        csv_path = os.path.join(d, nm + "_drift.csv")
        lines = ["frame,match_dx,match_dy,ncc,ncc2,margin,align_dx,align_dy,flag\n"]
        for i, (dx, dy, c1, c2, marg, flag) in enumerate(shifts):
            lines.append("%d,%d,%d,%.4f,%.4f,%.4f,%d,%d,%s\n"
                         % (i + 1, dx, dy, c1, c2, marg, -dx, -dy, flag))
        fh = open(csv_path, "w")
        try:
            fh.writelines(lines)
        finally:
            fh.close()
        IJ.log("Drift CSV: " + csv_path)

    mx = max(abs(dx) for dx, _, _, _, _, _ in shifts)
    my = max(abs(dy) for _, dy, _, _, _, _ in shifts)
    nflag = sum(1 for s in shifts if s[5] != "ok")
    IJ.log("Alignment done. max |dx|=%d px, max |dy|=%d px, flagged frames=%d."
           % (mx, my, nflag))
    return True


def main():
    dlg = JDialog()
    dlg.setTitle("Align drift to first frame")
    dlg.setModal(False)
    dlg.setResizable(False)
    dlg.setDefaultCloseOperation(JDialog.DO_NOTHING_ON_CLOSE)

    radSpinner = JSpinner(SpinnerNumberModel(SEARCH_RADIUS, 0, 99, 1))

    polBox = JComboBox()
    for item in ("bright", "dark"):
        polBox.addItem(item)
    polBox.setSelectedItem(POLARITY)

    refSpinner = JSpinner(SpinnerNumberModel(REF_FRAMES, 1, 99, 1))

    csvCheck = JCheckBox("Export shift CSV", EXPORT_CSV)

    status = JLabel(" ")
    bar = JProgressBar()
    bar.setVisible(False)
    bar.setForeground(Color.BLUE)
    bar.setPreferredSize(Dimension(120, 16))

    latch = [CountDownLatch(1)]
    state = {"action": "idle", "opts": None, "imp": None}

    def read_fields():
        radius = int(radSpinner.getValue())
        ref = int(refSpinner.getValue())
        if radius < 0 or ref < 1:
            return None
        return {"radius": radius, "pol": str(polBox.getSelectedItem()),
                "ref": ref, "csv": csvCheck.isSelected()}

    def on_draw(e):
        IJ.setTool(Toolbar.RECTANGLE)
        status.setText("ROI tool active; select an area ROI, then Align.")
        dlg.repaint()

    def on_align(e):
        imp = WindowManager.getCurrentImage()
        if imp is None:
            JOptionPane.showMessageDialog(
                dlg, "No image open.", "Input error",
                JOptionPane.WARNING_MESSAGE)
            return
        opts = read_fields()
        if opts is None:
            JOptionPane.showMessageDialog(
                dlg, "Search radius >= 0, ref frames >= 1 (integers).",
                "Input error", JOptionPane.WARNING_MESSAGE)
            return
        state["imp"] = imp
        state["opts"] = opts
        state["action"] = "align"
        status.setText("Aligning...")
        bar.setIndeterminate(True)
        bar.setVisible(True)
        dlg.repaint()
        latch[0].countDown()

    def on_cancel(e):
        state["action"] = "cancel"
        dlg.dispose()
        latch[0].countDown()

    class CloseAdapter(WindowAdapter):
        def windowClosing(self, e):
            on_cancel(None)

    dlg.addWindowListener(CloseAdapter())

    alignBtn = JButton("Align")
    drawBtn = JButton("Draw ROI")
    cancelBtn = JButton("Cancel")
    alignBtn.addActionListener(on_align)
    drawBtn.addActionListener(on_draw)
    cancelBtn.addActionListener(on_cancel)
    alignBtn.setFont(alignBtn.getFont().deriveFont(Font.BOLD))
    dlg.getRootPane().setDefaultButton(alignBtn)

    form = JPanel(GridLayout(0, 2, 6, 6))
    form.add(JLabel("ROI:", JLabel.RIGHT))
    form.add(drawBtn)
    form.add(JLabel("Search radius (px):", JLabel.RIGHT))
    form.add(radSpinner)
    form.add(JLabel("Polarity:", JLabel.RIGHT))
    form.add(polBox)
    form.add(JLabel("Ref frames:", JLabel.RIGHT))
    form.add(refSpinner)
    form.add(csvCheck)
    form.add(JLabel(""))

    bp = JPanel(BorderLayout(6, 6))
    bp.add(alignBtn, BorderLayout.WEST)
    bp.add(cancelBtn, BorderLayout.EAST)

    statusPanel = JPanel(BorderLayout(6, 4))
    statusPanel.add(status, BorderLayout.CENTER)
    statusPanel.add(bar, BorderLayout.EAST)

    south = JPanel(GridLayout(0, 1, 2, 2))
    south.add(bp)
    south.add(statusPanel)

    root = JPanel(BorderLayout(8, 8))
    root.add(form, BorderLayout.CENTER)
    root.add(south, BorderLayout.SOUTH)
    dlg.add(root)
    dlg.pack()
    dlg.setSize(380, dlg.getHeight())
    dlg.setLocationRelativeTo(None)
    dlg.setVisible(True)

    while True:
        latch[0].await()
        if state["action"] == "cancel":
            return
        ok = run_alignment(state["imp"], state["opts"])
        SwingUtilities.invokeLater(_FinishRunnable(bar, status, dlg, ok))
        latch[0] = CountDownLatch(1)


main()
