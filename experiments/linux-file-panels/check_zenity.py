"""Check keyboard input to real Zenity on the same private X11 display as the client."""
from prepare_sample import private_display, isolate, stop, require
from pathlib import Path
import os, subprocess, time, tempfile, sys

def drive(xdo, win, root, action, method):
    def key(k):
        require(xdo("getactivewindow") == win, "lost the dialog")
        xdo("key","--clearmodifiers", k)
        time.sleep(0.25)
    xdo("windowactivate","--sync",win)
    time.sleep(0.4)
    if action == "cancel":
        return key("Escape")
    if action in ("open","folder","save"):
        if action!="save": key("ctrl+l")
        key("ctrl+a")
        target = "out.txt" if action=="save" else root / ("letters.txt" if action == "open" else "Folder")
        clip = subprocess.Popen(["xclip","-selection","clipboard","-quiet"],stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            clip.stdin.write(str(target).encode())
            clip.stdin.close()
            time.sleep(0.3)
            key("ctrl+v")
            time.sleep(0.8)
        finally:
            stop(clip)
    if method=="paste":
        key("Return")
    elif method=="mnemonic":
        key("alt+s" if action=="save" else "alt+o")
    else:
        size = dict(pair.split("=",1) for pair in xdo("getwindowgeometry","--shell",win).splitlines())
        require(xdo("getactivewindow") == win, "lost dialog")
        xdo("mousemove","--window",win,str(int(size["WIDTH"])-58),str(int(size["HEIGHT"])-29),"click","1")

def snapshot(name):
    import base64, io
    from PIL import ImageGrab
    img = ImageGrab.grab(xdisplay=os.environ["DISPLAY"])
    img.thumbnail((840,560))
    data=io.BytesIO()
    img.convert("P",palette=1,colors=28).save(data,format="PNG",optimize=True)
    raw=base64.b64encode(data.getvalue()).decode()
    for i in range(0,len(raw),1800):
        print("frame-"+name,raw[i:i+1800])

def run(home, mode):
    env = {k: v for k, v in os.environ.items() if k in ("DISPLAY","XAUTHORITY","PATH","GDK_BACKEND","LIBGL_ALWAYS_SOFTWARE","XDG_SESSION_TYPE")}
    for item in ["runtime","Folder","Tiny","config"]:
        (home/item).mkdir(mode=0o700)
    env.update(LANG="C.UTF-8",HOME=str(home),XDG_CONFIG_HOME=str(home/"config"),XDG_RUNTIME_DIR=str(home/"runtime"),
               XDG_DATA_HOME=str(home/"data"),XDG_CACHE_HOME=str(home/"cache"),XDG_STATE_HOME=str(home/"state"),
               GSETTINGS_BACKEND="memory",GTK_USE_PORTAL="0",DBUS_SESSION_BUS_ADDRESS="unix:path="+str(home/"bus"))
    options = dict(cwd=home,env=env,stdin=subprocess.DEVNULL,preexec_fn=isolate)
    def xdo(*args):
        return subprocess.run(["xdotool",*args],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=5,**options).stdout.decode().strip()
    (home/"letters.txt").write_text("fixture\n")
    (home/"Tiny"/"letters.txt").write_text("fixture\n")
    bus = wm = None
    try:
        if mode=="connected":
            f=home/"bus.conf"
            f.write_text('<busconfig><type>session</type><listen>'+env["DBUS_SESSION_BUS_ADDRESS"]+'</listen><policy context="default"><allow own="*"/><allow send_destination="*"/><allow receive_sender="*"/></policy></busconfig>')
            bus=subprocess.Popen(["dbus-daemon","--config-file="+str(f),"--nofork","--print-address=1"],stdout=subprocess.PIPE,**options)
            require(bus.stdout.readline(),"no address")
        wm=subprocess.Popen(["openbox","--sm-disable"],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,**options)
        time.sleep(1)
        for method in ("paste",):
            chosen=[]
            for name, args in [
                ("open",["--multiple","--separator=//\n","--file-filter=TXT | *.[tT][xX][tT]"]),
                ("folder",["--directory","--filename="+str(home)+"/"]),
                ("save",["--filename="+str(home/"out.txt"),"--save","--confirm-overwrite"]),
                ("cancel",[])]:
                if method!="paste":
                    if name=="open": args+=["--filename="+str(home/"Tiny")+"/"]
                    if name=="folder": args=["--directory","--filename="+str(home/"Folder")+"/"]
                proc=subprocess.Popen(["zenity","--file-selection",*args],stdout=subprocess.PIPE,stderr=subprocess.PIPE,**options)
                try:
                    for _ in range(75):
                        if proc.poll() is not None: break
                        wins=xdo("search","--onlyvisible","--class","zenity").splitlines()
                        win=next((w for w in wins if xdo("getwindowpid",w)==str(proc.pid)),None)
                        if win: break
                        time.sleep(0.1)
                    if proc.poll() is None and win:
                        time.sleep(0.9)
                        drive(xdo,win,home,name,method)
                    output, err=proc.communicate(timeout=3)
                    expected = {"open":b"letters.txt","save":b"out.txt","folder":b"Folder"}
                    if name=="cancel":
                        assert proc.returncode==1 and not output
                    else:
                        assert proc.returncode==0 and output==os.fsencode(home)+b"/"+expected[name]+b"\n"
                    chosen.append(name)
                    print(mode,method,name,proc.returncode,repr(output[:260]),repr(err[-160:]),flush=True)
                except Exception as e:
                    if mode=="missing" and method=="paste": snapshot(name)
                    print(mode,method,name,type(e).__name__,xdo("getactivewindow","getwindowname")[:60],flush=True)
                finally:
                    stop(proc)
            require(chosen==["open","folder","save","cancel"], "native chooser checks failed")
    finally:
        stop(wm)
        stop(bus)

if __name__=="__main__":
    private_display()
    with tempfile.TemporaryDirectory(prefix="files3882-") as tmp:
        run(Path(tmp),sys.argv[1])
