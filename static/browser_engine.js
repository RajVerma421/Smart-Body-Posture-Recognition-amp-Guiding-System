'use strict';

/* In-browser vision engine used by the hosted (Vercel) deployment.
 *
 * A serverless function cannot reach the visitor's laptop camera, so the
 * camera stream, MediaPipe PoseLandmarker and the posture rules all run in
 * this browser tab. Nothing is uploaded or recorded.
 */
(function (global) {
  const analyzer = global.PostureAnalyzer;
  const THRESHOLDS = analyzer.THRESHOLDS;
  const MODEL_URL =
    'https://storage.googleapis.com/mediapipe-models/pose_landmarker/' +
    'pose_landmarker_lite/float16/1/pose_landmarker_lite.task';
  const CDN_BASES = [
    'https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@1.2.3',
    'https://unpkg.com/@mediapipe/tasks-vision@1.2.3',
  ];
  const TARGET_INTERVAL_MS = 50; // ~20 checks per second, as in the Python worker
  const FRAME_WIDTH = 960;
  const FRAME_HEIGHT = 540;

  const DEMO_PATTERNS = [
    {
      name: 'Good posture',
      ears: [[0.47, 0.30], [0.53, 0.30]],
      shoulders: [[0.40, 0.48], [0.60, 0.48]],
      hips: [[0.43, 0.78], [0.57, 0.78]],
    },
    {
      name: 'Head to one side',
      ears: [[0.58, 0.31], [0.64, 0.31]],
      shoulders: [[0.40, 0.48], [0.60, 0.48]],
      hips: [[0.43, 0.78], [0.57, 0.78]],
    },
    {
      name: 'Slouching',
      ears: [[0.54, 0.34], [0.60, 0.34]],
      shoulders: [[0.45, 0.50], [0.65, 0.50]],
      hips: [[0.39, 0.78], [0.53, 0.78]],
    },
    {
      name: 'Uneven shoulders',
      ears: [[0.49, 0.31], [0.55, 0.31]],
      shoulders: [[0.40, 0.44], [0.60, 0.52]],
      hips: [[0.43, 0.78], [0.57, 0.78]],
    },
  ];

  const SKELETON = [
    [0, 2], [0, 5], [2, 5], [7, 8], [7, 11], [8, 12],
    [11, 12], [11, 23], [12, 24], [23, 24],
  ];
  const DOTS = [0, 2, 5, 7, 8, 11, 12, 23, 24];

  function idleStatus(message) {
    return {
      status: 'Waiting',
      message: message || 'Start the camera to begin posture guidance.',
      score: 0,
      mode: 'idle',
      state: 'stopped',
      fps: 0,
      camera: 0,
      error: '',
      metrics: {},
      detected: false,
      landmarks: 0,
      scenario: '',
      checked: false,
      confidence: 0,
      thresholds: { ...THRESHOLDS },
      running: false,
      updated_at: Date.now() / 1000,
    };
  }

  function missingResult() {
    return {
      status: 'Not detected',
      message: 'Sit where your head and shoulders are visible.',
      score: 0,
      metrics: {},
      confidence: 0,
      thresholds: { ...THRESHOLDS },
      checked: false,
    };
  }

  function friendlyError(error) {
    const name = error && error.name ? error.name : '';
    if (name === 'NotAllowedError' || name === 'SecurityError') {
      return 'Camera permission was denied. Allow camera access for this site, then try again.';
    }
    if (name === 'NotFoundError' || name === 'DevicesNotFoundError') {
      return 'No camera was found on this device.';
    }
    if (name === 'NotReadableError' || name === 'TrackStartError') {
      return 'The camera is already being used by another app. Close it and try again.';
    }
    if (!global.isSecureContext && !/^localhost$|^127\.0\.0\.1$/.test(location.hostname)) {
      return 'Camera access needs a secure (HTTPS) connection.';
    }
    return error && error.message ? error.message : 'The posture engine could not start.';
  }

  class BrowserEngine {
    constructor(options) {
      this.kind = 'browser';
      this.video = options.video;
      this.canvas = options.canvas;
      this.ctx = this.canvas.getContext('2d');
      this.canvas.width = FRAME_WIDTH;
      this.canvas.height = FRAME_HEIGHT;
      this.smoother = new analyzer.StatusSmoother();
      this.statusData = idleStatus();
      this.stream = null;
      this.landmarker = null;
      this.raf = 0;
      this.running = false;
      this.mode = 'idle';
      this.state = 'stopped';
      this.lastTick = 0;
      this.lastTimestamp = 0;
      this.demoStartedAt = 0;
      this.frameTimes = [];
      this.generation = 0;
      this.tick = this.tick.bind(this);
    }

    status() {
      return { ...this.statusData, running: this.running };
    }

    async action(action) {
      if (action === 'stop') {
        this.stop();
        return { ok: true, action, state: 'stopped', mode: 'idle', message: 'Camera stopped' };
      }
      if (action === 'demo') {
        await this.startDemo();
        return {
          ok: true,
          action,
          state: 'demo',
          mode: 'demo',
          message: 'Demo mode running in your browser.',
        };
      }
      if (action === 'start' || action === 'live') {
        try {
          await this.startLive();
          return { ok: true, action: 'start', state: 'live', mode: 'live', message: 'Live guidance running' };
        } catch (error) {
          const reason = friendlyError(error);
          await this.startDemo(reason);
          return {
            ok: true,
            action: 'start',
            state: 'demo',
            mode: 'demo',
            message: `Camera unavailable — demo started. ${reason}`,
          };
        }
      }
      return { ok: false, error: "Unknown action. Use 'start', 'stop' or 'demo'." };
    }

    // ------------------------------------------------------------ lifecycle
    async ensureLandmarker() {
      if (this.landmarker) return;
      let lastError = null;
      for (const base of CDN_BASES) {
        try {
          const vision = await import(`${base}/vision_bundle.mjs`);
          const fileset = await vision.FilesetResolver.forVisionTasks(`${base}/wasm`);
          const options = (delegate) => ({
            baseOptions: { modelAssetPath: MODEL_URL, delegate },
            runningMode: 'VIDEO',
            numPoses: 1,
            minPoseDetectionConfidence: 0.6,
            minPosePresenceConfidence: 0.5,
            minTrackingConfidence: 0.6,
          });
          try {
            this.landmarker = await vision.PoseLandmarker.createFromOptions(fileset, options('GPU'));
          } catch (_) {
            this.landmarker = await vision.PoseLandmarker.createFromOptions(fileset, options('CPU'));
          }
          return;
        } catch (error) {
          lastError = error;
        }
      }
      throw new Error(`Pose model could not be loaded: ${lastError ? lastError.message : 'unknown error'}`);
    }

    async startLive() {
      if (!global.navigator || !navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        throw new Error('Camera access needs HTTPS or localhost in a supported browser.');
      }
      this.prepare('live', 'starting', 'Starting camera…',
        'Loading the pose model inside your browser. This can take a few seconds on first use.');
      await this.ensureLandmarker();
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: false,
        video: {
          facingMode: 'user',
          width: { ideal: 960 },
          height: { ideal: 540 },
        },
      });
      this.stream = stream;
      this.video.srcObject = stream;
      await this.video.play();
      this.mode = 'live';
      this.state = 'live';
      this.publish(idleStatus('Sit where your head and shoulders are visible to the camera.'),
        false, 0, '', '');
      this.startLoop();
    }

    async startDemo(reason = '') {
      this.stopCameraOnly();
      this.prepare('demo', 'demo', 'Demo mode',
        'Example postures change every five seconds. The same posture rules run in your browser.');
      this.mode = 'demo';
      this.state = 'demo';
      this.demoStartedAt = performance.now();
      this.statusData.error = reason;
      this.publish(
        {
          status: 'Demo mode',
          message: reason ? `Live camera unavailable — showing a guided demo. ${reason}` : 'Demo mode running.',
          score: 0,
          metrics: {},
          checked: false,
          confidence: 0,
        },
        false, 0, DEMO_PATTERNS[0].name, reason
      );
      this.startLoop();
    }

    prepare(mode, state, status, message) {
      this.generation += 1;
      this.smoother.reset();
      this.mode = mode;
      this.state = state;
      this.frameTimes = [];
      this.lastTick = 0;
      this.statusData = {
        ...idleStatus(message),
        status,
        mode,
        state,
        running: true,
      };
    }

    stopCameraOnly() {
      if (this.stream) {
        this.stream.getTracks().forEach((track) => track.stop());
        this.stream = null;
      }
      if (this.video) this.video.srcObject = null;
    }

    stop() {
      this.generation += 1;
      this.running = false;
      if (this.raf) cancelAnimationFrame(this.raf);
      this.raf = 0;
      this.stopCameraOnly();
      this.smoother.reset();
      this.mode = 'idle';
      this.state = 'stopped';
      this.statusData = idleStatus('Use Start camera to resume live guidance.');
      this.statusData.status = 'Camera stopped';
      this.ctx.clearRect(0, 0, this.canvas.width, this.canvas.height);
    }

    startLoop() {
      if (this.raf) cancelAnimationFrame(this.raf);
      this.running = true;
      this.raf = requestAnimationFrame(this.tick);
    }

    tick(now) {
      if (!this.running) return;
      this.raf = requestAnimationFrame(this.tick);
      if (now - this.lastTick < TARGET_INTERVAL_MS) return;
      this.lastTick = now;
      try {
        if (this.mode === 'live') this.processLive(now);
        else this.processDemo(now);
      } catch (error) {
        this.handleFailure(error);
      }
    }

    handleFailure(error) {
      const reason = friendlyError(error);
      if (this.mode !== 'live') return;
      this.running = false;
      if (this.raf) cancelAnimationFrame(this.raf);
      this.raf = 0;
      this.startDemo(reason);
    }

    // --------------------------------------------------------- frame work
    nextTimestamp(now) {
      this.lastTimestamp = Math.max(this.lastTimestamp + 1, Math.round(now));
      return this.lastTimestamp;
    }

    processLive(now) {
      if (!this.landmarker || this.video.readyState < 2 || !this.video.videoWidth) return;
      const result = this.landmarker.detectForVideo(this.video, this.nextTimestamp(now));
      const landmarks = result && result.landmarks && result.landmarks[0];
      if (!landmarks || landmarks.length <= 12) {
        this.drawLiveFrame(null);
        this.publish(missingResult(), false, 0, '', '');
        return;
      }
      const analysis = analyzer.analyzeLandmarks(landmarks, true);
      this.drawLiveFrame(landmarks, analysis);
      this.publish(analysis, true, landmarks.length, '', '');
    }

    processDemo(now) {
      const index = Math.floor((now - this.demoStartedAt) / 5000) % DEMO_PATTERNS.length;
      const pattern = DEMO_PATTERNS[index];
      const points = Array.from({ length: 33 }, () => ({ x: 0.5, y: 0.5, z: 0, visibility: 1 }));
      const set = (i, coords) => { points[i] = { x: coords[0], y: coords[1], z: 0, visibility: 0.99 }; };
      set(7, pattern.ears[0]);
      set(8, pattern.ears[1]);
      set(11, pattern.shoulders[0]);
      set(12, pattern.shoulders[1]);
      set(23, pattern.hips[0]);
      set(24, pattern.hips[1]);
      const headX = (pattern.ears[0][0] + pattern.ears[1][0]) / 2;
      const headY = (pattern.ears[0][1] + pattern.ears[1][1]) / 2 - 0.02;
      points[0] = { x: headX, y: headY, z: 0, visibility: 0.99 };
      points[2] = { x: headX - 0.025, y: headY + 0.01, z: 0, visibility: 0.99 };
      points[5] = { x: headX + 0.025, y: headY + 0.01, z: 0, visibility: 0.99 };

      const analysis = analyzer.analyzeLandmarks(points, true);
      analysis.scenario = pattern.name;
      this.drawDemoFrame(points, analysis, pattern.name);
      this.publish(analysis, true, points.length, pattern.name, '');
    }

    publish(analysis, detected, landmarkCount, scenario, error) {
      const smoothed = this.smoother.update(analysis);
      this.frameTimes.push(performance.now());
      const cutoff = performance.now() - 3000;
      while (this.frameTimes.length && this.frameTimes[0] < cutoff) this.frameTimes.shift();
      let fps = 0;
      if (this.frameTimes.length > 1) {
        const span = this.frameTimes[this.frameTimes.length - 1] - this.frameTimes[0];
        fps = span ? Math.round(((this.frameTimes.length - 1) * 1000) / span * 10) / 10 : 0;
      }
      this.statusData = {
        ...this.statusData,
        ...smoothed,
        running: true,
        mode: this.mode,
        state: this.state,
        fps,
        error: error || '',
        detected,
        landmarks: detected ? landmarkCount : 0,
        scenario,
        updated_at: Date.now() / 1000,
      };
    }

    // ------------------------------------------------------------ drawing
    pointX(point, mirrored) {
      return (mirrored ? 1 - point.x : point.x) * this.canvas.width;
    }

    pointY(point) {
      return point.y * this.canvas.height;
    }

    drawSkeleton(points, mirrored) {
      const ctx = this.ctx;
      ctx.save();
      ctx.strokeStyle = 'rgba(110, 210, 250, 0.95)';
      ctx.lineWidth = 3;
      ctx.lineCap = 'round';
      for (const [start, end] of SKELETON) {
        const a = points[start];
        const b = points[end];
        if (!a || !b) continue;
        ctx.beginPath();
        ctx.moveTo(this.pointX(a, mirrored), this.pointY(a));
        ctx.lineTo(this.pointX(b, mirrored), this.pointY(b));
        ctx.stroke();
      }
      ctx.fillStyle = '#ffffff';
      for (const index of DOTS) {
        const point = points[index];
        if (!point) continue;
        ctx.beginPath();
        ctx.arc(this.pointX(point, mirrored), this.pointY(point), 6, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.restore();
    }

    drawOverlay(result, demo) {
      const ctx = this.ctx;
      const width = this.canvas.width;
      const height = this.canvas.height;
      const good = result.status === 'Good posture';
      ctx.save();
      ctx.fillStyle = 'rgba(14, 20, 32, 0.94)';
      ctx.fillRect(0, 0, width, 62);
      ctx.fillStyle = good ? '#46be82' : demo ? '#f5be5a' : '#4696f0';
      ctx.font = '700 22px Inter, system-ui, sans-serif';
      ctx.fillText(String(result.status || ''), 18, 28);
      ctx.fillStyle = '#e1e8f2';
      ctx.font = '500 14px Inter, system-ui, sans-serif';
      ctx.fillText(String(result.message || '').slice(0, 78), 18, 51);
      const score = Number(result.score) || 0;
      if (score > 0) {
        ctx.fillStyle = '#232d3e';
        ctx.fillRect(width - 118, 14, 100, 32);
        ctx.fillStyle = good ? '#46be82' : '#f5be5a';
        ctx.font = '700 21px Inter, system-ui, sans-serif';
        ctx.fillText(`${score}/100`, width - 108, 37);
      }
      if (demo) {
        ctx.fillStyle = '#232d3e';
        ctx.fillRect(16, height - 48, 196, 34);
        ctx.fillStyle = '#f5be5a';
        ctx.font = '700 17px Inter, system-ui, sans-serif';
        ctx.fillText('DEMO MODE', 28, height - 24);
      }
      ctx.restore();
    }

    drawLiveFrame(points, result) {
      const ctx = this.ctx;
      const width = this.canvas.width;
      const height = this.canvas.height;
      ctx.clearRect(0, 0, width, height);
      ctx.fillStyle = '#0b1220';
      ctx.fillRect(0, 0, width, height);
      if (points && this.video.readyState >= 2) {
        ctx.save();
        ctx.translate(width, 0);
        ctx.scale(-1, 1);
        ctx.drawImage(this.video, 0, 0, width, height);
        ctx.restore();
        this.drawSkeleton(points, true);
      }
      this.drawOverlay(result || missingResult(), false);
    }

    drawDemoFrame(points, result, scenario) {
      const ctx = this.ctx;
      const width = this.canvas.width;
      const height = this.canvas.height;
      const gradient = ctx.createLinearGradient(0, 0, 0, height);
      gradient.addColorStop(0, '#1c2230');
      gradient.addColorStop(1, '#303d52');
      ctx.fillStyle = gradient;
      ctx.fillRect(0, 0, width, height);
      ctx.strokeStyle = 'rgba(255,255,255,0.035)';
      ctx.lineWidth = 1;
      for (let y = 40; y < height; y += 40) {
        ctx.beginPath();
        ctx.moveTo(0, y);
        ctx.lineTo(width, y);
        ctx.stroke();
      }
      this.drawSkeleton(points, false);
      this.drawOverlay(result, true);
      ctx.fillStyle = 'rgba(8, 15, 28, 0.85)';
      ctx.fillRect(width - 250, height - 48, 234, 34);
      ctx.fillStyle = '#dbe6f5';
      ctx.font = '700 15px Inter, system-ui, sans-serif';
      ctx.fillText(scenario, width - 240, height - 24);
    }
  }

  global.PostureBrowserEngine = BrowserEngine;
})(window);
