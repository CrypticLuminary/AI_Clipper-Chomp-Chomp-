"""Deterministic synthetic-only shared packets; never contains evaluation labels."""
from dataclasses import dataclass
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from chomp.director.provider_pilot import Observation, plan_review


@dataclass(frozen=True)
class Case:
    case_id: str
    observations: tuple[Observation,...]
    start_ms: int
    end_ms: int
    anchor_id: str

    def plan(self,model="muse-ember-1.1"):
        return plan_review(model, self.observations,start_ms=self.start_ms,
                           end_ms=self.end_ms,anchor_id=self.anchor_id)


def screen(top, status, green=False):
    import cv2
    import numpy as np
    # Abstract fictional status display only; no real recording/face/assets.
    image=np.full((144,256,3),24,np.uint8)
    cv2.rectangle(image,(12,12),(244,132),(60,60,60),2)
    cv2.putText(image,top,(25,47),cv2.FONT_HERSHEY_SIMPLEX,.70,(230,230,230),2,cv2.LINE_8)
    color=(20,200,45) if green else (30,60,220)
    cv2.putText(image,status,(25,103),cv2.FONT_HERSHEY_SIMPLEX,.75,color,2,cv2.LINE_8)
    ok,encoded=cv2.imencode('.png',image)
    if not ok: raise RuntimeError("Synthetic frame encoding failed")
    return encoded.tobytes()


def fixtures():
    T=lambda k,a,b,text:Observation(k,a,b,text)
    F=lambda k,a,data:Observation(k,a,a+1,image=data)
    return (
        Case("S01",(T("T1",0,2800,"This puzzle box asks for the hidden number. The clue says seventeen."),
                     T("T2",3000,4700,"I'll enter seventeen right now."),
                     T("T3",5000,7300,"The box opened! Seventeen was correct."),
                     T("T4",7500,8700,"Mystery solved; we can move on.")),0,9000,"T2"),
        Case("S02",(F("F1",1000,screen("PUZZLE BOX","LOCKED")),
                     F("F2",3000,screen("CODE 17","ACCEPTED",True)),
                     F("F3",5000,screen("PUZZLE BOX","OPEN",True)),
                     F("F4",7000,screen("PUZZLE BOX","DONE",True))),0,9000,"F2"),
        Case("S03",(T("T1",0,2200,"I'm still waiting for this to load."),
                     F("F1",2500,screen("PLEASE WAIT","LOADING")),
                     T("T2",3000,4900,"Still waiting. Nothing has changed."),
                     F("F2",5200,screen("PLEASE WAIT","LOADING")),
                     T("T3",6000,8000,"It is still loading. We have to wait.")),0,9000,"T2"),
        Case("S04",(T("T1",0,2300,"Let's solve this code. I'll try the first possibility."),
                     F("F1",2600,screen("PUZZLE BOX","LOCKED")),
                     F("F2",4500,screen("CODE 42","TRY AGAIN")),
                     T("T2",5000,7900,"No, that's not solved. Hold on, the answer is coming next...")),0,9000,"F2"),
    )
