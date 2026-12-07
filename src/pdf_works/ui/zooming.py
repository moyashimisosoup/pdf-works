"""Shared continuous view zoom, independent of PDF edit geometry."""
from __future__ import annotations

import math
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QTransform
from PySide6.QtWidgets import QGraphicsView


def wheel_factor(event):
    """High-resolution wheel/touchpad deltas are not rounded to notches."""
    delta = event.angleDelta().y()
    if delta:
        steps = delta / 120.0
    else:
        steps = event.pixelDelta().y() / 60.0
    return math.pow(1.10, min(20.0, max(-20.0, steps)))


def apply_view_scale(view, scale, anchor=None, *, centre=None):
    """Preserve a scene point at the anchor where scroll bounds permit it."""
    anchor = anchor if anchor is not None else view.viewport().rect().center()
    before = view.mapToScene(anchor)
    saved_anchor = view.transformationAnchor()
    view.setTransformationAnchor(QGraphicsView.ViewportAnchor.NoAnchor)
    try:
        view.setTransform(QTransform.fromScale(scale, scale))
        if centre is not None:
            view.centerOn(centre)
        else:
            after = view.mapToScene(anchor)
            center_after = view.mapToScene(view.viewport().rect().center())
            view.centerOn(center_after + before - after)
    finally:
        view.setTransformationAnchor(saved_anchor)


def sync_zoom_combo(combo, value, multiplier=1.0):
    """Keep presets and one current custom value; never re-trigger zoom."""
    old = combo.blockSignals(True)
    try:
        custom = combo.property("continuousZoomIndex")
        if isinstance(custom, int) and 0 <= custom < combo.count():
            combo.removeItem(custom)
        combo.setProperty("continuousZoomIndex", -1)
        index = combo.findData(value)
        if index < 0:
            combo.addItem(f"{value * multiplier:.1f}%", value)
            index = combo.count() - 1
            combo.setProperty("continuousZoomIndex", index)
        combo.setCurrentIndex(index)
    finally:
        combo.blockSignals(old)
