import cv2

def test_indexes(max_index=10, backend=cv2.CAP_DSHOW):
    working = []
    for i in range(max_index):
        cap = cv2.VideoCapture(i, backend)
        if not cap.isOpened():
            cap.release()
            continue

        ok, frame = cap.read()
        if ok and frame is not None:
            h, w = frame.shape[:2]
            print(f"[OK] index={i}  size={w}x{h}")
            working.append(i)
        else:
            print(f"[OPEN] index={i} لكن ما في فريم")
        cap.release()

    print("Working indexes:", working)

if __name__ == "__main__":
    test_indexes(max_index=20)