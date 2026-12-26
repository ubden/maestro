import math, struct, wave, sys
sr=44100; dur=15.0; n=int(sr*dur)
chords=[(220.00,261.63,329.63),(174.61,220.00,261.63),(261.63,329.63,392.00),(196.00,246.94,293.66)]
arp=[0,1,2,1]
buf=[0.0]*n
seg=dur/4
for i in range(n):
    t=i/sr; ci=min(int(t/seg),3); lt=t-ci*seg
    env=min(1,lt/1.0)*min(1,(seg-lt)/0.8+0.2)
    s=0
    for f in chords[ci]:
        for d in (-0.4,0.4):
            s+=math.sin(2*math.pi*(f+d*0.05)*t)*0.07
        s+=math.sin(2*math.pi*f*2*t)*0.015
    s*=env
    s+=math.sin(2*math.pi*chords[ci][0]/2*t)*0.12*env
    # arpeggio, 8th notes at 100 bpm
    step=0.3; k=int(t/step); at=t-k*step
    f=chords[ci][arp[k%4]]*2
    a=math.exp(-at*7)
    s+=(math.sin(2*math.pi*f*t)+0.3*math.sin(2*math.pi*f*2*t))*0.10*a
    # soft pulse
    bt=t%0.6
    s+=math.sin(2*math.pi*(55+60*math.exp(-bt*25))*bt)*0.22*math.exp(-bt*9)*min(1,t/3)
    buf[i]=s
m=max(abs(x) for x in buf)
fade=int(sr*1.5)
with wave.open(sys.argv[1],'w') as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
    out=bytearray()
    for i,x in enumerate(buf):
        g=min(1,i/(sr*1.0))*min(1,(n-i)/fade)
        out+=struct.pack('<h',int(x/m*0.85*g*32767))
    w.writeframes(bytes(out))
