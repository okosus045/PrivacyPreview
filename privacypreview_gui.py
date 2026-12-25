"""Native desktop local redaction editor: source stays read-only."""
from __future__ import annotations

from pathlib import Path
from threading import Thread
from queue import Queue, Empty
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from PIL import Image, ImageTk
from privacypreview import Rect, load_screenshot, redact, export_png, find_ocr

BG='#10171c'; PANEL='#202a32'; EDGE='#35424c'; TEXT='#e3eef1'; MUTED='#9aadb7'; ACCENT='#72d9c4'; AMBER='#ffc46a'
FONT=('Segoe UI',10)


class Editor:
    def __init__(self, win, initial=None):
        self.win=win
        self.source=None
        self.path=None
        self.accepted=[]
        self.pending=[]
        self.history=[]
        self.ocr_busy=False
        self.results=Queue()
        self.photo=None
        self.scale=(1.0,1.0)
        self.origin=(0,0)
        self.drag=None
        self.resize_after=None
        self.preview_original=tk.BooleanVar(value=False)
        self.zoom=tk.StringVar(value='Fit')
        self.lang=tk.StringVar(value='eng')
        self.status=tk.StringVar(value='Open a screenshot. Nothing is uploaded or changed.')
        self.selection=[]
        self.build()
        if initial:
            self.open(Path(initial))

    def build(self):
        w=self.win
        w.title('PrivacyPreview — Local screenshot redaction')
        w.geometry('1260x790'); w.minsize(890,560);w.configure(bg=BG)
        style=ttk.Style(w);style.theme_use('clam')
        style.configure('.',background=BG,foreground=TEXT,font=FONT,borderwidth=0)
        style.configure('TFrame',background=BG)
        style.configure('TLabel',background=BG,foreground=TEXT)
        style.configure('Muted.TLabel',foreground=MUTED)
        style.configure('Accent.TLabel',foreground=ACCENT)
        style.configure('TButton',background=PANEL,foreground=TEXT,padding=(11,8),bordercolor=EDGE,borderwidth=1)
        style.map('TButton',background=[('active','#334653'),('disabled','#1b2329')],foreground=[('disabled','#788993')])
        style.configure('Primary.TButton',background='#22675b',foreground='#fff')
        style.map('Primary.TButton',background=[('active','#327f71'),('disabled','#1b2329')])
        style.configure('TEntry',fieldbackground=PANEL,foreground=TEXT,insertcolor=TEXT,padding=6)
        style.configure('TCheckbutton',background=BG,foreground=TEXT,padding=5)
        style.map('TCheckbutton',background=[('active',BG)])
        style.configure('TCombobox',fieldbackground=PANEL,foreground=TEXT,padding=4,arrowcolor=MUTED)
        style.map('TCombobox',fieldbackground=[('readonly',PANEL)],foreground=[('readonly',TEXT)])
        style.configure('Treeview',background=PANEL,fieldbackground=PANEL,foreground=TEXT,rowheight=32,borderwidth=0)
        style.configure('Treeview.Heading',background=BG,foreground=MUTED,padding=6,font=('Segoe UI',9,'bold'))
        style.map('Treeview',background=[('selected','#36545b')],foreground=[('selected',TEXT)])
        style.configure('TScrollbar',background=EDGE,troughcolor=BG,arrowcolor=MUTED)
        style.configure('Horizontal.TProgressbar',troughcolor=PANEL,background=ACCENT)
        outer=ttk.Frame(w,padding=(20,15));outer.pack(fill='both',expand=True)
        outer.columnconfigure(0,weight=1);outer.rowconfigure(3,weight=1)
        head=ttk.Frame(outer);head.grid(row=0,column=0,sticky='ew')
        ttk.Label(head,text='PrivacyPreview',font=('Segoe UI',25,'bold')).pack(side='left')
        ttk.Label(head,text='LOCAL  /  NO UPLOADS',style='Accent.TLabel',font=('Segoe UI',10,'bold')).pack(side='right')
        ttk.Label(outer,text='Protect screenshots before sharing. Draw solid masks over sensitive details.',style='Muted.TLabel').grid(row=1,column=0,sticky='w',pady=(0,13))
        toolbar=ttk.Frame(outer);toolbar.grid(row=2,column=0,sticky='ew',pady=(0,12))
        self.open_btn=ttk.Button(toolbar,text='Open image…',command=self.open);self.open_btn.pack(side='left',padx=(0,6))
        self.ocr_btn=ttk.Button(toolbar,text='Find sensitive text',command=self.ocr,state='disabled');self.ocr_btn.pack(side='left',padx=3)
        ttk.Label(toolbar,text='OCR:',style='Muted.TLabel').pack(side='left',padx=(8,2))
        ttk.Entry(toolbar,textvariable=self.lang,width=10).pack(side='left')
        self.undo_btn=ttk.Button(toolbar,text='Undo',command=self.undo,state='disabled');self.undo_btn.pack(side='left',padx=(12,3))
        self.export_btn=ttk.Button(toolbar,text='Export protected PNG…',command=self.export,style='Primary.TButton',state='disabled');self.export_btn.pack(side='right',padx=(8,0))
        body=ttk.Panedwindow(outer,orient='horizontal');body.grid(row=3,column=0,sticky='nsew')
        viewing=ttk.Frame(body);side=ttk.Frame(body,padding=(14,0,0,0));body.add(viewing,weight=3);body.add(side,weight=1)
        viewing.columnconfigure(0,weight=1);viewing.rowconfigure(1,weight=1)
        bar=ttk.Frame(viewing);bar.grid(row=0,column=0,columnspan=2,sticky='ew',pady=(0,6))
        self.mode_label=ttk.Label(bar,text='PROTECTED PREVIEW',style='Accent.TLabel',font=('Segoe UI',10,'bold'));self.mode_label.pack(side='left')
        ttk.Checkbutton(bar,text='Show original',variable=self.preview_original,command=self.render).pack(side='right')
        zoom=ttk.Combobox(bar,state='readonly',textvariable=self.zoom,values=['Fit','50%','100%','150%','200%'],width=7);zoom.pack(side='right',padx=(8,4));zoom.bind('<<ComboboxSelected>>',lambda _:self.render(reset=True))
        self.canvas=tk.Canvas(viewing,background='#0a0f13',highlightthickness=0,cursor='crosshair');self.canvas.grid(row=1,column=0,sticky='nsew')
        sy=ttk.Scrollbar(viewing,orient='vertical',command=self.canvas.yview);sy.grid(row=1,column=1,sticky='ns')
        sx=ttk.Scrollbar(viewing,orient='horizontal',command=self.canvas.xview);sx.grid(row=2,column=0,sticky='ew')
        self.canvas.configure(xscrollcommand=sx.set,yscrollcommand=sy.set)
        self.canvas.bind('<ButtonPress-1>',self.press);self.canvas.bind('<B1-Motion>',self.move);self.canvas.bind('<ButtonRelease-1>',self.release)
        self.canvas.bind('<Configure>',self.resize)
        self.canvas.bind('<MouseWheel>',lambda e:self.canvas.yview_scroll(-int(e.delta/120),'units'))
        self.canvas.bind('<Button-4>',lambda _:self.canvas.yview_scroll(-3,'units'));self.canvas.bind('<Button-5>',lambda _:self.canvas.yview_scroll(3,'units'))
        side.columnconfigure(0,weight=1);side.rowconfigure(2,weight=1)
        ttk.Label(side,text='MASKS & SUGGESTIONS',style='Muted.TLabel',font=('Segoe UI',10,'bold')).grid(row=0,column=0,sticky='w')
        self.count=ttk.Label(side,text='0 applied   •   0 pending',style='Accent.TLabel');self.count.grid(row=1,column=0,sticky='w',pady=(4,9))
        self.tree=ttk.Treeview(side,columns=('state',),show='tree headings',selectmode='extended',height=10)
        self.tree.heading('#0',text='Region');self.tree.heading('state',text='Status')
        self.tree.column('#0',width=195,minwidth=130);self.tree.column('state',width=88,minwidth=74)
        self.tree.grid(row=2,column=0,sticky='nsew')
        self.tree.tag_configure('pending',foreground=AMBER);self.tree.tag_configure('applied',foreground=ACCENT)
        self.tree.bind('<<TreeviewSelect>>',lambda _:self.render())
        actions=ttk.Frame(side);actions.grid(row=3,column=0,sticky='ew',pady=(8,6));actions.columnconfigure(0,weight=1);actions.columnconfigure(1,weight=1)
        self.accept_btn=ttk.Button(actions,text='Apply selected',command=self.accept_selected,state='disabled');self.accept_btn.grid(row=0,column=0,sticky='ew',padx=(0,5),pady=(0,5))
        self.all_btn=ttk.Button(actions,text='Apply all',command=self.accept_all,state='disabled');self.all_btn.grid(row=0,column=1,sticky='ew',pady=(0,5))
        self.remove_btn=ttk.Button(actions,text='Remove / dismiss',command=self.remove,state='disabled');self.remove_btn.grid(row=1,column=0,columnspan=2,sticky='ew')
        ttk.Label(side,text='HOW IT WORKS',style='Muted.TLabel',font=('Segoe UI',10,'bold')).grid(row=4,column=0,sticky='w',pady=(10,5))
        ttk.Label(side,text='• Drag on the image to create an opaque black mask.\n• Amber dashed boxes are OCR suggestions. They stay visible until you apply them.\n• Names, addresses and QR codes often require manual masks.\n• Always inspect the final copy before sending.',wraplength=275,justify='left').grid(row=5,column=0,sticky='new')
        footer=ttk.Frame(outer);footer.grid(row=4,column=0,sticky='ew',pady=(12,0));footer.columnconfigure(0,weight=1)
        ttk.Label(footer,textvariable=self.status,style='Muted.TLabel').grid(row=0,column=0,sticky='w')
        self.progress=ttk.Progressbar(footer,mode='indeterminate',length=130);self.progress.grid(row=0,column=1,sticky='e')
        w.bind('<Control-o>',lambda _:self.open());w.bind('<Control-z>',lambda _:self.undo());w.bind('<Control-s>',lambda _:self.export())
        self.win.after(80,self.render)

    def remember(self):
        self.history.append((list(self.accepted),list(self.pending)))
        if len(self.history)>100:self.history.pop(0)

    def refresh(self):
        selected=set(self.tree.selection())
        for item in self.tree.get_children():self.tree.delete(item)
        for typ, items in [('applied',self.accepted),('pending',self.pending)]:
            for i,r in enumerate(items):
                ident=f'{typ}:{i}'
                self.tree.insert('', 'end',iid=ident,text=r.label,values=(typ.title(),),tags=(typ,))
                if ident in selected:self.tree.selection_add(ident)
        self.count.configure(text=f'{len(self.accepted)} applied   •   {len(self.pending)} pending')
        self.undo_btn.configure(state='normal' if self.history else 'disabled')
        self.ocr_btn.configure(state='normal' if self.source is not None and not self.ocr_busy else 'disabled')
        self.export_btn.configure(state='normal' if self.source is not None else 'disabled')
        self.all_btn.configure(state='normal' if self.pending else 'disabled')
        self.accept_btn.configure(state='normal' if self.pending else 'disabled')
        self.remove_btn.configure(state='normal' if self.pending or self.accepted else 'disabled')
        self.render()

    def open(self,path=None):
        if self.ocr_busy:
            return
        if path is None:
            file=filedialog.askopenfilename(filetypes=[('Images','*.png *.jpg *.jpeg *.webp *.bmp *.tiff *.tif'),('All files','*')])
            if not file:return
            path=Path(file)
        if self.source is not None and (self.accepted or self.pending):
            if not messagebox.askyesno('Open another image','Discard the current editing session? The original image is unchanged.'):
                return
        try:
            original=load_screenshot(path)
        except Exception as exc:
            messagebox.showerror('Cannot open image',str(exc));return
        self.source=original;self.path=path;self.accepted=[];self.pending=[];self.history=[]
        self.preview_original.set(False);self.zoom.set('Fit')
        self.status.set(f'{path.name}  •  {original.width} × {original.height}  •  Drag to mask')
        self.refresh();self.render(reset=True)

    def resize(self,_):
        if self.resize_after is not None:self.win.after_cancel(self.resize_after)
        self.resize_after=self.win.after(140,self._resize_done)

    def _resize_done(self):
        self.resize_after=None;self.render()

    def render(self,reset=False):
        if self.drag is not None:return
        self.canvas.delete('all')
        width=max(1,self.canvas.winfo_width());height=max(1,self.canvas.winfo_height())
        if self.source is None:
            self.canvas.create_text(width//2,height//2,text='Open a screenshot to start',fill=MUTED,font=('Segoe UI',16))
            return
        img=self.source if self.preview_original.get() else redact(self.source,self.accepted)
        self.mode_label.configure(text='ORIGINAL — UNREDACTED' if self.preview_original.get() else 'PROTECTED PREVIEW',foreground=AMBER if self.preview_original.get() else ACCENT)
        if self.zoom.get()=='Fit':
            scale=min((width-20)/img.width,(height-20)/img.height,1.0)
        else:scale=float(self.zoom.get().rstrip('%'))/100
        # Keep display buffers bounded; export is always full resolution.
        scale=max(0.001,min(scale,(12_000_000/(img.width*img.height))**0.5))
        dw=max(1,round(img.width*scale));dh=max(1,round(img.height*scale))
        self.scale=(dw/img.width,dh/img.height)
        xs,ys=self.scale
        ox=max(0,(width-dw)//2);oy=max(0,(height-dh)//2);self.origin=(ox,oy)
        self.photo=ImageTk.PhotoImage(img.resize((dw,dh),Image.Resampling.LANCZOS))
        self.canvas.create_image(ox,oy,anchor='nw',image=self.photo)
        self.canvas.configure(scrollregion=(0,0,max(width,dw+ox),max(height,dh+oy)))
        if reset:self.canvas.xview_moveto(0);self.canvas.yview_moveto(0)
        selected=set(self.tree.selection())
        for typ,items in [('applied',self.accepted),('pending',self.pending)]:
            for i,r in enumerate(items):
                if typ=='applied' and not self.preview_original.get() and f'{typ}:{i}' not in selected:continue
                if typ=='applied' and self.preview_original.get():color=ACCENT
                elif typ=='pending':color=AMBER
                else:color=ACCENT
                coords=(ox+r.x1*xs,oy+r.y1*ys,ox+r.x2*xs,oy+r.y2*ys)
                self.canvas.create_rectangle(*coords,outline=color,dash=(4,3) if typ=='pending' else (),width=3 if f'{typ}:{i}' in selected else 1)

    def coords(self,e):
        x=self.canvas.canvasx(e.x);y=self.canvas.canvasy(e.y)
        ox,oy=self.origin
        xs,ys=self.scale
        return (max(0,min(self.source.width,(x-ox)/xs)),max(0,min(self.source.height,(y-oy)/ys)))

    def press(self,e):
        if self.source is None:return
        self.drag=self.coords(e);self.canvas.delete('drag')

    def move(self,e):
        if self.drag is None:return
        x,y=self.coords(e);sx,sy=self.drag;ox,oy=self.origin;xs,ys=self.scale
        self.canvas.delete('drag');self.canvas.create_rectangle(ox+sx*xs,oy+sy*ys,ox+x*xs,oy+y*ys,fill='black',outline=ACCENT,width=2,tags='drag')

    def release(self,e):
        if self.drag is None:return
        start=self.drag;self.drag=None;end=self.coords(e);self.canvas.delete('drag')
        r=Rect.from_drag(*start,*end,*self.source.size)
        if r is not None and r.x2-r.x1>=2 and r.y2-r.y1>=2:
            self.remember();self.accepted.append(r);self.preview_original.set(False)
            self.status.set('Mask applied. Source unchanged.');self.refresh()
        else:self.render()

    def undo(self):
        if not self.history:return
        self.accepted,self.pending=self.history.pop();self.refresh();self.status.set('Last edit undone.')

    def _selected(self,typ):
        return sorted(int(i.split(':')[1]) for i in self.tree.selection() if i.startswith(typ+':'))

    def accept_selected(self):
        ids=self._selected('pending')
        if not ids:return
        self.remember();self.accepted.extend(self.pending[i] for i in ids)
        self.pending=[r for i,r in enumerate(self.pending) if i not in ids];self.preview_original.set(False);self.refresh()
        self.status.set('Selected suggestions applied. Inspect the protected image.')

    def accept_all(self):
        if not self.pending:return
        self.remember();self.accepted.extend(self.pending);self.pending=[];self.preview_original.set(False);self.refresh()
        self.status.set('All current suggestions applied; OCR may have missed other sensitive details.')

    def remove(self):
        a=set(self._selected('applied'));p=set(self._selected('pending'))
        if not a and not p:return
        self.remember();self.accepted=[r for i,r in enumerate(self.accepted) if i not in a];self.pending=[r for i,r in enumerate(self.pending) if i not in p];self.refresh();self.status.set('Selected regions removed or dismissed.')

    def ocr(self):
        if self.source is None or self.ocr_busy:return
        self.ocr_busy=True;self.ocr_btn.configure(state='disabled');self.open_btn.configure(state='disabled');self.progress.start(18)
        self.status.set('Running installed Tesseract locally…')
        src=self.source.copy();lang=self.lang.get().strip()
        def worker():
            try:self.results.put(('done',find_ocr(src,lang)))
            except Exception as exc:self.results.put(('error',str(exc)))
        Thread(target=worker,daemon=True).start();self.win.after(80,self.poll)

    def poll(self):
        try:kind,data=self.results.get_nowait()
        except Empty:self.win.after(80,self.poll);return
        self.ocr_busy=False;self.progress.stop();self.open_btn.configure(state='normal')
        if kind=='error':messagebox.showwarning('OCR unavailable',data);self.status.set('OCR unavailable. Manual masking works offline.')
        else:
            self.remember();self.pending=data
            self.status.set(f'{len(data)} possible text regions. Suggestions are not applied automatically.')
        self.refresh()

    def export(self):
        if self.source is None:return
        if self.ocr_busy:
            messagebox.showwarning('OCR still running','Wait for the local OCR suggestions or export after it finishes.');return
        if self.pending and not messagebox.askyesno('Pending suggestions',f'{len(self.pending)} suggestions are not applied and may remain visible. Export only the applied masks?'):
            return
        if not self.accepted and not messagebox.askyesno('No masks','No opaque masks have been applied. Export only a metadata-stripped copy?'):
            return
        self.preview_original.set(False);self.render()
        name=filedialog.asksaveasfilename(defaultextension='.png',initialfile='protected.png',filetypes=[('Flattened PNG','*.png')]);
        if not name:return
        try:export_png(self.source,self.accepted,Path(name),allow_unmasked=not self.accepted)
        except (OSError,ValueError) as exc:messagebox.showerror('Export failed',str(exc));return
        self.status.set('Created a new flattened PNG. Original unchanged.')
        messagebox.showinfo('Exported','Protected PNG created. Inspect that new file before sharing. OCR and masks may miss sensitive details.')


def launch(initial=None):
    try:root=tk.Tk()
    except tk.TclError as exc:raise RuntimeError(str(exc)) from exc
    Editor(root,initial);root.mainloop();return 0

if __name__=='__main__':launch()
