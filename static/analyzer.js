'use strict';

/* JavaScript port of posture_analyzer.py.
 *
 * The hosted (Vercel) build has no Python backend and no access to the
 * visitor's camera from the server, so the same confidence-aware rules run in
 * the browser. Keep this file aligned with posture_analyzer.py.
 */
(function (global) {
  const NOSE = 0;
  const LEFT_EYE = 2;
  const RIGHT_EYE = 5;
  const LEFT_EAR = 7;
  const RIGHT_EAR = 8;
  const LEFT_SHOULDER = 11;
  const RIGHT_SHOULDER = 12;
  const LEFT_HIP = 23;
  const RIGHT_HIP = 24;

  const MIN_VISIBILITY = 0.35;
  const LOW_VISIBILITY = 0.25;
  const MIN_SHOULDER_WIDTH = 0.03;

  const THRESHOLDS = Object.freeze({
    head_offset: 0.20,
    shoulder_tilt: 0.14,
    torso_lean: 0.26,
  });
  const PENALTY_SPANS = Object.freeze({
    head_offset: 0.28,
    shoulder_tilt: 0.22,
    torso_lean: 0.34,
  });
  const PENALTY_MAX = Object.freeze({
    head_offset: 45,
    shoulder_tilt: 25,
    torso_lean: 25,
  });
  const ANALYSIS_STATUSES = new Set(['Good posture', 'Posture needs attention']);

  const ADJUST_RESULT = Object.freeze({
    status: 'Adjust position',
    message: 'Keep your head and shoulders visible to the laptop camera.',
    score: 0,
    checked: false,
  });

  function getPoint(points, index) {
    return index >= 0 && index < points.length ? points[index] : null;
  }

  function visibility(point) {
    if (!point) return 1.0;
    const raw = typeof point.visibility === 'number' ? point.visibility : 1.0;
    if (!Number.isFinite(raw)) return 1.0;
    return Math.max(0.0, Math.min(1.0, raw));
  }

  function xy(point) {
    return [Number(point.x) || 0, Number(point.y) || 0];
  }

  function mid(a, b) {
    return [(a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0];
  }

  function isNumber(value) {
    return typeof value === 'number' && Number.isFinite(value);
  }

  function penalty(value, name) {
    const excess = Math.max(0.0, value - THRESHOLDS[name]);
    return Math.min(PENALTY_MAX[name], (excess / PENALTY_SPANS[name]) * PENALTY_MAX[name]);
  }

  function scoreFromMetrics(metrics) {
    let total = 0.0;
    for (const [name, value] of Object.entries(metrics || {})) {
      if (Object.prototype.hasOwnProperty.call(THRESHOLDS, name) && isNumber(value)) {
        total += penalty(value, name);
      }
    }
    return Math.max(0, Math.min(100, Math.round(100.0 - total)));
  }

  function headCenter(points) {
    const candidates = [];
    const confidences = [];
    const nose = getPoint(points, NOSE);
    if (nose) {
      const confidence = visibility(nose);
      candidates.push({ point: xy(nose), weight: 1.2 * Math.max(confidence, 0.05) });
      confidences.push(confidence);
    }
    for (const [first, second, weight] of [
      [LEFT_EYE, RIGHT_EYE, 1.0],
      [LEFT_EAR, RIGHT_EAR, 0.7],
    ]) {
      const left = getPoint(points, first);
      const right = getPoint(points, second);
      if (!left || !right) continue;
      const pairVisibility = Math.min(visibility(left), visibility(right));
      candidates.push({
        point: mid(xy(left), xy(right)),
        weight: weight * Math.max(pairVisibility, 0.05),
      });
      confidences.push(visibility(left), visibility(right));
    }
    if (!candidates.length) return [null, 0.0];
    const total = candidates.reduce((sum, item) => sum + item.weight, 0);
    const x = candidates.reduce((sum, item) => sum + item.point[0] * item.weight, 0) / total;
    const y = candidates.reduce((sum, item) => sum + item.point[1] * item.weight, 0) / total;
    return [[x, y], Math.max(...confidences)];
  }

  function visibleHipMid(points, shoulderMid, shoulderWidth) {
    const left = getPoint(points, LEFT_HIP);
    const right = getPoint(points, RIGHT_HIP);
    if (!left || !right) return null;
    const confidence = Math.min(visibility(left), visibility(right));
    if (confidence < LOW_VISIBILITY) return null;
    const leftXy = xy(left);
    const rightXy = xy(right);
    const hipWidth = Math.hypot(rightXy[0] - leftXy[0], rightXy[1] - leftXy[1]);
    const hipMid = mid(leftXy, rightXy);
    const plausibleWidth = 0.4 * shoulderWidth <= hipWidth && hipWidth <= 2.5 * shoulderWidth;
    const belowShoulders = hipMid[1] > shoulderMid[1];
    if (!plausibleWidth || !belowShoulders) return null;
    return [hipMid, confidence];
  }

  function higherScreenSide(left, right) {
    const leftIsScreenLeft = left[0] <= right[0];
    if (left[1] < right[1]) return leftIsScreenLeft ? 'left' : 'right';
    return leftIsScreenLeft ? 'right' : 'left';
  }

  function adjustResult(includeMetrics) {
    const result = { ...ADJUST_RESULT };
    if (includeMetrics) {
      result.metrics = {};
      result.thresholds = { ...THRESHOLDS };
      result.confidence = 0.0;
    }
    return result;
  }

  function analyzeLandmarks(points, includeMetrics = false) {
    const list = Array.from(points || []);
    if (list.length <= RIGHT_SHOULDER) return adjustResult(includeMetrics);

    const leftShoulderPoint = getPoint(list, LEFT_SHOULDER);
    const rightShoulderPoint = getPoint(list, RIGHT_SHOULDER);
    if (!leftShoulderPoint || !rightShoulderPoint) return adjustResult(includeMetrics);

    const [headCenterPoint, headConfidence] = headCenter(list);
    if (!headCenterPoint) return adjustResult(includeMetrics);

    const leftShoulder = xy(leftShoulderPoint);
    const rightShoulder = xy(rightShoulderPoint);
    const shoulderMid = mid(leftShoulder, rightShoulder);
    const shoulderWidth = Math.hypot(
      rightShoulder[0] - leftShoulder[0],
      rightShoulder[1] - leftShoulder[1]
    );
    if (shoulderWidth < MIN_SHOULDER_WIDTH) return adjustResult(includeMetrics);

    const shoulderConfidence = Math.min(
      visibility(leftShoulderPoint),
      visibility(rightShoulderPoint)
    );

    const metrics = {
      head_offset: Math.abs(headCenterPoint[0] - shoulderMid[0]) / shoulderWidth,
      shoulder_tilt: Math.abs(leftShoulder[1] - rightShoulder[1]) / shoulderWidth,
      torso_lean: null,
    };

    let confidence;
    const hip = visibleHipMid(list, shoulderMid, shoulderWidth);
    if (hip) {
      const [hipMid, hipConfidence] = hip;
      metrics.torso_lean = Math.abs(shoulderMid[0] - hipMid[0]) / shoulderWidth;
      confidence = Math.min(headConfidence, shoulderConfidence, hipConfidence);
    } else {
      confidence = Math.min(headConfidence, shoulderConfidence);
    }

    const issues = [];
    const headDx = headCenterPoint[0] - shoulderMid[0];
    if (metrics.head_offset > THRESHOLDS.head_offset) {
      const side = headDx > 0 ? 'right' : 'left';
      issues.push(`Centre your head — it appears to the ${side} of your shoulders.`);
    }
    if (metrics.shoulder_tilt > THRESHOLDS.shoulder_tilt) {
      const higher = higherScreenSide(leftShoulder, rightShoulder);
      issues.push(`Level your shoulders — the ${higher} side sits higher.`);
    }
    if (isNumber(metrics.torso_lean) && metrics.torso_lean > THRESHOLDS.torso_lean) {
      issues.push('Sit tall and bring your upper body back over your hips.');
    }

    const score = scoreFromMetrics(metrics);
    const result = issues.length
      ? {
          status: 'Posture needs attention',
          message: issues.join(' • '),
          score,
        }
      : {
          status: 'Good posture',
          message: 'Nice! Keep your shoulders relaxed and take regular movement breaks.',
          score,
        };

    if (includeMetrics) {
      result.metrics = Object.fromEntries(
        Object.entries(metrics).map(([name, value]) => [name, isNumber(value) ? Number(value.toFixed(3)) : null])
      );
      result.thresholds = { ...THRESHOLDS };
      result.confidence = Number(confidence.toFixed(2));
    }
    if (confidence < MIN_VISIBILITY) {
      result.message += ' Some points are hard to see — move into better light.';
    }
    result.checked = true;
    return result;
  }

  class Ring {
    constructor(maxLength) {
      this.maxLength = Math.max(1, maxLength);
      this.items = [];
    }
    push(value) {
      this.items.push(value);
      if (this.items.length > this.maxLength) this.items.shift();
    }
    clear() {
      this.items = [];
    }
    average() {
      if (!this.items.length) return 0;
      return this.items.reduce((sum, value) => sum + value, 0) / this.items.length;
    }
  }

  class StatusSmoother {
    constructor(scoreWindow = 8, confirmFrames = 3, metricWindow = 6) {
      this.scores = new Ring(scoreWindow);
      this.metricWindow = Math.max(1, metricWindow);
      this.metrics = new Map();
      this.confirmFrames = Math.max(1, confirmFrames);
      this.status = 'Waiting';
      this.message = 'Start the camera to begin posture guidance.';
      this.candidate = '';
      this.candidateCount = 0;
      this.seen = false;
    }

    averagedMetrics() {
      const result = {};
      for (const [name, ring] of this.metrics.entries()) {
        if (ring.items.length) result[name] = Number(ring.average().toFixed(3));
      }
      return result;
    }

    update(result) {
      const status = String(result.status || 'Waiting');
      const rawScore = Number(result.score);
      const score = Number.isFinite(rawScore) ? Math.trunc(rawScore) : 0;
      const checked = result.checked !== false;
      const usable = checked && ANALYSIS_STATUSES.has(status);

      if (!usable) {
        this.scores.clear();
        this.metrics.clear();
        var averageScore = score;
      } else {
        this.scores.push(score);
        const rawMetrics = result.metrics;
        if (rawMetrics && typeof rawMetrics === 'object') {
          for (const [name, value] of Object.entries(rawMetrics)) {
            if (isNumber(value)) {
              if (!this.metrics.has(name)) this.metrics.set(name, new Ring(this.metricWindow));
              this.metrics.get(name).push(value);
            }
          }
        }
        const averaged = this.averagedMetrics();
        averageScore = Object.keys(averaged).length
          ? scoreFromMetrics(averaged)
          : Math.round(this.scores.average());
      }

      if (!this.seen) {
        this.seen = true;
        this.status = status;
        this.candidate = '';
        this.candidateCount = 0;
      } else if (status === this.status) {
        this.candidate = '';
        this.candidateCount = 0;
      } else if (status === this.candidate) {
        this.candidateCount += 1;
        if (this.candidateCount >= this.confirmFrames) {
          this.status = status;
          this.candidate = '';
          this.candidateCount = 0;
        }
      } else {
        this.candidate = status;
        this.candidateCount = 1;
      }

      const smoothed = { ...result };
      smoothed.status = this.status;
      smoothed.message = this.status === status ? String(result.message || '') : this.message;
      smoothed.score = averageScore;
      if (usable) {
        const averaged = this.averagedMetrics();
        if (Object.keys(averaged).length) smoothed.metrics = averaged;
      }
      this.message = smoothed.message;
      return smoothed;
    }

    reset() {
      this.scores.clear();
      this.metrics.clear();
      this.status = 'Waiting';
      this.message = 'Start the camera to begin posture guidance.';
      this.candidate = '';
      this.candidateCount = 0;
      this.seen = false;
    }
  }

  global.PostureAnalyzer = {
    THRESHOLDS,
    analyzeLandmarks,
    scoreFromMetrics,
    StatusSmoother,
  };
})(typeof window !== 'undefined' ? window : globalThis);
