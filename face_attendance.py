import io
from PIL import Image

def read_image(raw):
    import numpy as np
    with Image.open(io.BytesIO(raw)) as im:
        if im.width*im.height > 4000000: raise ValueError('Image too large')
        im=im.convert('RGB'); im.thumbnail((640,640)); return np.array(im)

def gaze(raw):
    import mediapipe as mp
    import numpy as np
    image=read_image(raw)
    with mp.solutions.face_mesh.FaceMesh(static_image_mode=True, max_num_faces=2, refine_landmarks=True) as mesh:
        faces=mesh.process(image).multi_face_landmarks
    if not faces or len(faces)!=1: raise ValueError('Keep exactly one face in view')
    p=np.array([(v.x*image.shape[1],v.y*image.shape[0]) for v in faces[0].landmark])
    ratios=[]
    for a,b,t,d,iris in [(33,133,159,145,468),(362,263,386,374,473)]:
        axis=p[b]-p[a]; width=np.linalg.norm(axis)
        if width<12 or np.linalg.norm(p[d]-p[t])/width<.12: raise ValueError('Keep your eyes open and move closer')
        ratios.append(float(np.dot(p[iris]-p[a],axis)/(width*width)))
    return float(np.mean(ratios))

def matches(value, baseline, target):
    delta=value-baseline
    return abs(delta)<.065 if target==0 else target*delta>.075

def verify(photo, frames, direction):
    import face_recognition as fr
    def encoding(raw):
        image=read_image(raw); loc=fr.face_locations(image)
        if len(loc)!=1: raise ValueError('Keep exactly one face inside the frame')
        return fr.face_encodings(image,loc)[0]
    ref=encoding(photo)
    if direction not in (-1,1): raise ValueError('Invalid challenge')
    baseline=gaze(frames[0])
    for raw,target in zip(frames,[0,direction,0,-direction,0]):
        if fr.face_distance([ref],encoding(raw))[0]>.52: raise ValueError('Face does not match registered photo')
        if not matches(gaze(raw),baseline,target): raise ValueError('Eye movement not verified. Retry in good lighting.')
