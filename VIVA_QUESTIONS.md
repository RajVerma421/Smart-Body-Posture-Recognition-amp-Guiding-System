# Viva Questions and Short Answers

**1. What is the project?**  
It is a webcam-based application that estimates body landmarks and provides basic posture guidance.

**2. What problem does it address?**  
It helps users notice possible alignment issues while studying or working at a computer.

**3. Why did you choose Python?**  
Python has accessible computer-vision libraries and lets us build a prototype quickly.

**4. What is Flask used for?**  
In the local deployment, Flask serves the shared web page, streams the camera feed, and provides the latest status as JSON. The hosted deployment is static and does not need Flask.

**5. What is OpenCV?**  
OpenCV is a computer-vision library used here to capture frames, convert colors, flip frames, and draw overlays.

**6. What is MediaPipe Pose?**  
It is a pose-estimation solution that identifies body landmarks from images or video. This project uses the modern Tasks API (`PoseLandmarker`) with a locally cached model file.

**7. What is a landmark?**  
A landmark is an estimated point on the body, such as an ear, shoulder, or hip.

**8. How does the system decide the posture status?**  
It compares scale-invariant landmark ratios using simple thresholds, weighted by landmark confidence, and returns a status and tip.

**9. Is the score medically accurate?**  
No. It is a simple educational indicator, not a clinically validated measurement.

**10. Does the app save webcam video?**  
No. The current implementation processes frames locally and does not write video to disk.

**11. What if the body is not visible?**  
The app asks the user to adjust position so the required landmarks can be detected.

**12. What are the main limitations?**  
Camera angle, lighting, partial visibility, and heuristic thresholds can affect results.

**13. How can you measure accuracy?**  
Create a labelled test set, compare predictions with labels, and calculate metrics such as accuracy, precision, recall, and a confusion matrix.

**14. What is the role of JavaScript?**  
It updates the score and alignment indicators and sends Start/Stop/Demo commands through one of two engines. Locally it polls the Flask JSON API; on Vercel it drives the browser camera engine directly.

**15. What can be improved next?**  
Add calibration, sitting/standing modes, break reminders, opt-in summaries, and evaluation on labelled data.

**16. Why is no extra hardware required?**  
The system uses a normal laptop webcam and runs on the laptop itself.

**17. How do you test the analyzer?**  
Unit tests check the returned fields, detect head/shoulder/upper-back issues, verify that low visibility still gives guidance with a lighting hint, and confirm that missing required points request adjustment.

**18. What is the main contribution?**  
A simple integrated prototype connecting pose estimation, rule-based analysis, a local Flask backend or browser engine, and a shared browser dashboard.

**19. Why is a background worker used?**  
A single thread owns the webcam and pose model and publishes only the newest frame/status. This prevents several browser tabs from opening the camera repeatedly and keeps the stream smooth.

**20. What happens if the webcam is missing?**  
The app switches to Demo mode, which runs the same analyzer on synthetic landmarks, and displays the reason in the dashboard.

**21. How do you reduce incorrect suggestions?**  
The head centre combines nose, eye and ear points by visibility, shoulder width uses true point distance, low-confidence hip points are ignored, and the score, bars and status are averaged over several frames before display.

**22. Why can the app be deployed on Vercel?**<br>
A serverless function cannot access a visitor's laptop camera. The deployed build therefore serves the same HTML/CSS/JS as a static site and runs MediaPipe Tasks and the posture rules inside the browser.

**23. Does the hosted version duplicate the Python logic?**<br>
No. `static/analyzer.js` is a direct port of the thresholds, scoring and smoothing in `posture_analyzer.py`. Both engines send the same status shape to the same dashboard.

**24. Is webcam data uploaded on Vercel?**<br>
No. Frames are read by `getUserMedia` and processed in the tab; the canvas overlay, landmarks and tips are drawn locally. Only the public model/WASM files are fetched by the browser.
