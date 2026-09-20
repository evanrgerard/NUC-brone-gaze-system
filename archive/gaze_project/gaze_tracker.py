import cv2
import mediapipe as mp
import numpy as np
from ultralytics import YOLO
import skfuzzy as fuzz
from skfuzzy import control as ctrl
import copy
from collections import deque # REVISI: Diperlukan untuk menyimpan riwayat

# --- Part I: Fuzzy Inference System (FIS) Definition ---
def create_fuzzy_controller():
    # 1. Define Antecedents (Inputs)
    proximity = ctrl.Antecedent(np.arange(0, 1.01, 0.01), 'proximity')
    speech_status = ctrl.Antecedent(np.arange(0, 2, 1), 'speech_status')
    pointing_gesture = ctrl.Antecedent(np.arange(0, 2, 1), 'pointing_gesture')
    body_orientation = ctrl.Antecedent(np.arange(0, 2, 1), 'body_orientation')
    direct_gaze = ctrl.Antecedent(np.arange(0, 2, 1), 'direct_gaze')
    angle = ctrl.Antecedent(np.arange(0, 1.01, 0.01), 'angle')
    waving_gesture = ctrl.Antecedent(np.arange(0, 2, 1), 'waving_gesture')

    # 2. Define Consequent (Output)
    priority = ctrl.Consequent(np.arange(0, 1.01, 0.01), 'priority')

    # 3. Define Membership Functions for Inputs
    proximity['Far'] = fuzz.trimf(proximity.universe, [0, 0, 0.6])
    proximity['Close'] = fuzz.trimf(proximity.universe, [0.5, 1.0, 1.0])

    speech_status['Not_Speaking'] = fuzz.trimf(speech_status.universe, [0, 0, 1])
    speech_status['Speaking'] = fuzz.trimf(speech_status.universe, [0, 1, 1])
    
    pointing_gesture['Not_Pointing'] = fuzz.trimf(pointing_gesture.universe, [0, 0, 1])
    pointing_gesture['Pointing'] = fuzz.trimf(pointing_gesture.universe, [0, 1, 1])

    waving_gesture['Not_Waving'] = fuzz.trimf(waving_gesture.universe, [0, 0, 1])
    waving_gesture['Waving'] = fuzz.trimf(waving_gesture.universe, [0, 1, 1])

    body_orientation['Away'] = fuzz.trimf(body_orientation.universe, [0, 0, 1])
    body_orientation['Facing'] = fuzz.trimf(body_orientation.universe, [0, 1, 1])

    direct_gaze['Indirect'] = fuzz.trimf(direct_gaze.universe, [0, 0, 1])
    direct_gaze['Direct'] = fuzz.trimf(direct_gaze.universe, [0, 1, 1])
    
    angle['Center'] = fuzz.trimf(angle.universe, [0, 0, 0.3])
    angle['Mid'] = fuzz.trimf(angle.universe, [0.2, 0.5, 0.8])
    angle['Edge'] = fuzz.trimf(angle.universe, [0.7, 1.0, 1.0])

    # 4. Define Membership Functions for Output
    priority['Very_Low'] = fuzz.trimf(priority.universe, [0, 0, 0.2])
    priority['Low'] = fuzz.trimf(priority.universe, [0.1, 0.3, 0.5])
    priority['Medium'] = fuzz.trimf(priority.universe, [0.4, 0.6, 0.8])
    priority['High'] = fuzz.trimf(priority.universe, [0.7, 0.85, 1.0])
    priority['Very_High'] = fuzz.trimf(priority.universe, [0.9, 1.0, 1.0])

    # 5. Define Fuzzy Rules
    rule_speech_dominant = ctrl.Rule(speech_status['Speaking'], priority['Very_High'])
    rule1 = ctrl.Rule(speech_status['Speaking'] & proximity['Close'], priority['Very_High'])
    rule3 = ctrl.Rule((pointing_gesture['Pointing'] | waving_gesture['Waving']) & proximity['Close'], priority['High'])
    rule4 = ctrl.Rule(proximity['Close'] & direct_gaze['Direct'] & angle['Center'], priority['High'])
    rule5 = ctrl.Rule(pointing_gesture['Pointing'] | waving_gesture['Waving'], priority['Medium'])
    rule6 = ctrl.Rule(proximity['Close'] & body_orientation['Facing'], priority['Medium'])
    rule7 = ctrl.Rule(direct_gaze['Direct'] | angle['Center'], priority['Low'])
    rule8 = ctrl.Rule(body_orientation['Facing'], priority['Low'])
    rule9 = ctrl.Rule(proximity['Far'] & (body_orientation['Away'] | angle['Edge']), priority['Very_Low'])
    
    # --- CORRECTED DEFAULT RULE ---
    rule_default = ctrl.Rule(proximity['Far'] | proximity['Close'], priority['Very_Low'])

    priority_ctrl_system = ctrl.ControlSystem([
        rule_speech_dominant, rule1, rule3, rule4, rule5, rule6, rule7, rule8, rule9, rule_default
    ])
    
    return ctrl.ControlSystemSimulation(priority_ctrl_system)

# --- Part II & III: Configuration & Helper Functions ---
PRIORITY_COLORS = [(0, 255, 0), (0, 255, 255), (255, 255, 0), (0, 165, 255)]
DEFAULT_COLOR = (200, 200, 200)
YOLO_CONF_THRESHOLD = 0.55 
YOLO_IOU_THRESHOLD = 0.7
yolo_model = YOLO('yolo11s.pt')
mp_holistic = mp.solutions.holistic
mp_pose = mp.solutions.pose
mp_drawing = mp.solutions.drawing_utils

# REVISI: Fungsi disederhanakan untuk mengembalikan cues dan lip_distance
def extract_cues(person_results):
    cues = {"speech": 0, "pointing": 0, "waving": 0, "body_orientation": 0, "direct_gaze": 0}
    
    if not person_results.pose_landmarks or person_results.pose_landmarks.landmark[0].visibility < 0.5:
        return cues, 0 # Mengembalikan jarak bibir 0 jika tidak ada landmark

    pose_lm = person_results.pose_landmarks.landmark
    left_shoulder, right_shoulder = pose_lm[mp_pose.PoseLandmark.LEFT_SHOULDER], pose_lm[mp_pose.PoseLandmark.RIGHT_SHOULDER]
    if left_shoulder.visibility > 0.6 and right_shoulder.visibility > 0.6 and abs(left_shoulder.y - right_shoulder.y) < 0.15:
        cues["body_orientation"] = 1
    
    lip_distance = 0
    if person_results.face_landmarks:
        face_lm = person_results.face_landmarks.landmark
        nose = face_lm[1]
        if 0.2 < nose.x < 0.8: cues["direct_gaze"] = 1
        # Logika 'speech' dipindahkan ke loop utama
        lip_distance = abs(face_lm[13].y - face_lm[14].y)
    
    for hand_id, hand_landmarks in enumerate([person_results.left_hand_landmarks, person_results.right_hand_landmarks]):
        if hand_landmarks:
            lm = hand_landmarks.landmark
            if lm[8].y < lm[6].y and lm[12].y > lm[10].y:
                cues["pointing"] = 1
            
            shoulder_lm = pose_lm[mp_pose.PoseLandmark.LEFT_SHOULDER] if hand_id == 0 else pose_lm[mp_pose.PoseLandmark.RIGHT_SHOULDER]
            if shoulder_lm.visibility > 0.5:
                if (lm[0].y < shoulder_lm.y) and (lm[8].y < lm[6].y and lm[20].y < lm[18].y):
                    cues["waving"] = 1
    return cues, lip_distance

# --- Part IV: Initialization and Main Loop ---
fis_controller = create_fuzzy_controller()
cap = cv2.VideoCapture(0)
cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
drawing_spec_dots = mp_drawing.DrawingSpec(color=(0, 0, 255), thickness=1, circle_radius=1)
drawing_spec_lines = mp_drawing.DrawingSpec(color=(220, 220, 220), thickness=1)

# REVISI: Inisialisasi untuk riwayat dan stabilitas target
person_histories = {}
current_target_id = None

with mp_holistic.Holistic(min_detection_confidence=0.5, min_tracking_confidence=0.5) as holistic:
    while cap.isOpened():
        ret, frame = cap.read()
        if not ret: break
        
        frame_height, frame_width, _ = frame.shape
        image_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        yolo_results = yolo_model(image_rgb, classes=0, conf=YOLO_CONF_THRESHOLD, iou=YOLO_IOU_THRESHOLD, verbose=False)
        
        detected_people = []
        for i, box in enumerate(yolo_results[0].boxes):
            x1, y1, x2, y2 = map(int, box.xyxy[0])
            padding = 30
            x1_pad, y1_pad = max(0, x1 - padding), max(0, y1 - padding)
            x2_pad, y2_pad = min(frame.shape[1], x2 + padding), min(frame.shape[0], y2 + padding)
            
            person_crop = image_rgb[y1_pad:y2_pad, x1_pad:x2_pad]
            if person_crop.size == 0: continue
            
            results_mp = holistic.process(person_crop)
            cues, lip_distance = extract_cues(results_mp) # Panggil fungsi yang sudah direvisi
            
            detected_people.append({
                'id': i, 'cues': cues, 'bbox_yolo': (x1, y1, x2, y2), 
                'score': 0, 'results_mp': results_mp, 'crop_dims': (person_crop.shape[1], person_crop.shape[0]), 
                'crop_bbox_padded': (x1_pad, y1_pad, x2_pad, y2_pad),
                'lip_distance': lip_distance # Simpan jarak bibir
            })
        
        # --- Part V: Score Calculation using FIS ---
        # REVISI: Gunakan BBOX area untuk proximity, bukan pose area
        all_bbox_areas = [(p['bbox_yolo'][2] - p['bbox_yolo'][0]) * (p['bbox_yolo'][3] - p['bbox_yolo'][1]) for p in detected_people]
        max_bbox_area = max(all_bbox_areas) if all_bbox_areas else 1

        for p in detected_people:
            # Kalkulasi Proximity yang benar
            bbox_area = (p['bbox_yolo'][2] - p['bbox_yolo'][0]) * (p['bbox_yolo'][3] - p['bbox_yolo'][1])
            proximity_value = bbox_area / max_bbox_area
            p['cues']['proximity'] = proximity_value
            
            # Kalkulasi Angle
            x1, _, x2, _ = p['bbox_yolo']
            person_center_x = (x1 + x2) / 2
            frame_center_x = frame_width / 2
            angle_value = abs(person_center_x - frame_center_x) / frame_center_x
            p['cues']['angle'] = angle_value

            # REVISI: Logika deteksi bicara berbasis varians
            p_id = p['id']
            if p_id not in person_histories:
                person_histories[p_id] = deque(maxlen=10)
            person_histories[p_id].append(p['lip_distance'])
            
            if len(person_histories[p_id]) == 10:
                variance = np.var(list(person_histories[p_id]))
                print(f"ID: {p['id']}, Variance: {variance:.6f}") # Untuk debugging
                if variance > 0.00008:
                    p['cues']['speech'] = 1
                else:
                    p['cues']['speech'] = 0

            # Provide inputs to the FIS
            fis_controller.input['proximity'] = proximity_value
            fis_controller.input['speech_status'] = p['cues']['speech']
            fis_controller.input['pointing_gesture'] = p['cues']['pointing']
            fis_controller.input['waving_gesture'] = p['cues']['waving']
            fis_controller.input['body_orientation'] = p['cues']['body_orientation']
            fis_controller.input['direct_gaze'] = p['cues']['direct_gaze']
            fis_controller.input['angle'] = angle_value
            
            fis_controller.compute()
            p['score'] = fis_controller.output['priority']

        # REVISI: Logika Histeresis untuk Stabilitas Target
        sorted_people = sorted(detected_people, key=lambda p: p['score'], reverse=True)
        if sorted_people:
            new_top_person = sorted_people[0]
            if current_target_id is None or current_target_id not in [p['id'] for p in detected_people]:
                current_target_id = new_top_person['id']
            else:
                current_target_score = 0
                for person in detected_people:
                    if person['id'] == current_target_id:
                        current_target_score = person['score']
                        break
                if new_top_person['score'] > current_target_score * 1.15:
                    current_target_id = new_top_person['id']

        # --- Part VI: Rank-Based Visualization ---
        for rank, p in enumerate(sorted_people):
            x1, y1, x2, y2 = p['bbox_yolo']
            color = PRIORITY_COLORS[rank] if rank < len(PRIORITY_COLORS) else DEFAULT_COLOR
            
            # (Kode visualisasi landmark tidak diubah)
            results_denormalized = copy.deepcopy(p['results_mp'])
            for landmark_type in ['face_landmarks', 'pose_landmarks', 'left_hand_landmarks', 'right_hand_landmarks']:
                if getattr(results_denormalized, landmark_type):
                    for landmark in getattr(results_denormalized, landmark_type).landmark:
                        landmark.x = (landmark.x * p['crop_dims'][0] + p['crop_bbox_padded'][0]) / frame_width
                        landmark.y = (landmark.y * p['crop_dims'][1] + p['crop_bbox_padded'][1]) / frame_height
            mp_drawing.draw_landmarks(frame, results_denormalized.face_landmarks, mp_holistic.FACEMESH_TESSELATION, landmark_drawing_spec=drawing_spec_dots, connection_drawing_spec=drawing_spec_lines)
            mp_drawing.draw_landmarks(frame, results_denormalized.pose_landmarks, mp_holistic.POSE_CONNECTIONS, landmark_drawing_spec=drawing_spec_dots, connection_drawing_spec=drawing_spec_lines)
            mp_drawing.draw_landmarks(frame, results_denormalized.left_hand_landmarks, mp_holistic.HAND_CONNECTIONS, landmark_drawing_spec=drawing_spec_dots, connection_drawing_spec=drawing_spec_lines)
            mp_drawing.draw_landmarks(frame, results_denormalized.right_hand_landmarks, mp_holistic.HAND_CONNECTIONS, landmark_drawing_spec=drawing_spec_dots, connection_drawing_spec=drawing_spec_lines)
            
            cv2.rectangle(frame, (x1, y1), (x2, y2), color, 3)

            # REVISI: Logika label disesuaikan dengan histeresis
            is_target = p['id'] == current_target_id
            score_val = p['score']
            label = f"P:{rank + 1} | Score: {score_val:.2f}"
            if is_target:
                label = f"TARGET (P:{rank + 1}) | Score: {score_val:.2f}"
            
            (w, h), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.7, 2)
            cv2.rectangle(frame, (x1, y1 - h - 15), (x1 + w + 5, y1), color, -1)
            cv2.putText(frame, label, (x1 + 5, y1 - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 2)
            
            y_offset = 30
            for cue, val in p['cues'].items():
                text = f"- {cue}: {val:.2f}"
                cv2.putText(frame, text, (x1, y2 + y_offset), cv2.FONT_HERSHEY_PLAIN, 1.2, color, 1)
                y_offset += 20
        
        cv2.imshow('Fuzzy Gaze Model v11 (English) - REVISED', frame)
        if cv2.waitKey(5) & 0xFF == ord('q'): break

cap.release()
cv2.destroyAllWindows()