use clap::Parser;
use privacypreview::*;
use std::path::PathBuf;
#[derive(Parser)]
#[command(version, about)]
struct Args {
    image: Option<PathBuf>,
    #[arg(long)]
    gui: bool,
    #[arg(long)]
    mask: Vec<String>,
    #[arg(long)]
    suggest: bool,
    #[arg(long, default_value = "eng")]
    ocr_lang: String,
    #[arg(long)]
    accept_suggestions: bool,
    #[arg(long)]
    output: Option<PathBuf>,
    #[arg(long)]
    allow_unmasked: bool,
}
fn main() {
    if let Err(e) = run() {
        eprintln!("PrivacyPreview: {e}");
        std::process::exit(1)
    }
}
fn run() -> Result<()> {
    let a = Args::parse();
    if a.gui || a.image.is_none() {
        #[cfg(feature = "gui")]
        return gui(a);
        #[cfg(not(feature = "gui"))]
        return Err("GUI feature not built".into());
    }
    let im = load(&a.image.unwrap())?;
    let mut masks = a
        .mask
        .iter()
        .map(|m| parse_rect(m))
        .collect::<Result<Vec<_>>>()?;
    if a.suggest || a.accept_suggestions {
        let r = suggest(&im, &a.ocr_lang, &|| false)?;
        for b in &r {
            println!("{}: {},{},{},{}", b.label, b.x1, b.y1, b.x2, b.y2);
        }
        println!("OCR suggestions are incomplete. Review image manually; values are not printed.");
        if a.accept_suggestions {
            masks.extend(r)
        }
    }
    if let Some(p) = a.output {
        export(&im, &masks, &p, a.allow_unmasked)?;
        println!("New flattened PNG written. Review the exported copy before sharing.");
    } else if !a.suggest {
        return Err("Specify --output or --suggest or --gui".into());
    }
    Ok(())
}
#[cfg(feature = "gui")]
fn gui(a: Args) -> Result<()> {
    use eframe::egui as e;
    use image::RgbImage;
    use std::sync::{
        atomic::{AtomicBool, Ordering},
        mpsc, Arc,
    };
    type Job = (mpsc::Receiver<Result<Vec<Rect>>>, Arc<AtomicBool>);
    struct App {
        path: Option<PathBuf>,
        im: Option<RgbImage>,
        tex: Option<e::TextureHandle>,
        masks: Vec<Rect>,
        suggestions: Vec<Rect>,
        lang: String,
        job: Option<Job>,
        protected: bool,
        zoom: f32,
        fit: bool,
        drag: Option<e::Pos2>,
        msg: String,
        allow_none: bool,
        allow_pending: bool,
    }
    impl App {
        fn open(&mut self, ctx: &e::Context, path: PathBuf) {
            match load(&path) {
                Ok(im) => {
                    self.path = Some(path);
                    self.im = Some(im);
                    self.masks.clear();
                    self.suggestions.clear();
                    self.allow_none = false;
                    self.allow_pending = false;
                    self.refresh(ctx);
                    self.msg = "Draw black masks over private details.".into()
                }
                Err(e) => self.msg = e.to_string(),
            }
        }
        fn refresh(&mut self, ctx: &e::Context) {
            if let Some(im) = &self.im {
                let image = if self.protected {
                    match redact(im, &self.masks) {
                        Ok(protected) => Some(protected),
                        Err(err) => {
                            self.tex = None;
                            self.msg = format!("Protected preview unavailable: {err}");
                            return;
                        }
                    }
                } else {
                    None
                };
                let src = image.as_ref().unwrap_or(im);
                let thumb = image::imageops::thumbnail(src, 4096, 4096);
                self.tex = Some(ctx.load_texture(
                    "local screenshot",
                    e::ColorImage::from_rgb(
                        [thumb.width() as usize, thumb.height() as usize],
                        thumb.as_raw(),
                    ),
                    Default::default(),
                ));
            }
        }
    }
    impl eframe::App for App {
        fn update(&mut self, ctx: &e::Context, _: &mut eframe::Frame) {
            if self.im.is_none() {
                if let Some(p) = self.path.take() {
                    self.open(ctx, p)
                }
            }
            if let Some((rx, _)) = &self.job {
                match rx.try_recv() {
                    Ok(r) => {
                        match r {
                            Ok(v) => {
                                self.suggestions = v;
                                self.allow_pending = false;
                                self.msg = format!(
                                    "{} suggested boxes; review manually.",
                                    self.suggestions.len()
                                )
                            }
                            Err(e) => self.msg = e.to_string(),
                        }
                        self.job = None
                    }
                    Err(mpsc::TryRecvError::Disconnected) => {
                        self.msg = "OCR worker stopped".into();
                        self.job = None
                    }
                    _ => ctx.request_repaint_after(std::time::Duration::from_millis(100)),
                }
            }
            let mut refresh = false;
            e::SidePanel::left("control").default_width(345.).resizable(true).show(ctx,|ui|{ui.heading("PrivacyPreview");ui.small("Opaque local redaction • not anonymization guarantee");ui.separator();ui.add_enabled_ui(self.job.is_none(),|ui|{if ui.button("Open screenshot").clicked(){if let Some(p)=rfd::FileDialog::new().pick_file(){self.open(ctx,p)}}ui.label(self.path.as_ref().and_then(|p|p.file_name()).map(|s|s.to_string_lossy()).unwrap_or_default());ui.horizontal(|ui|{if ui.checkbox(&mut self.protected,"Protected preview").changed(){refresh=true}ui.checkbox(&mut self.fit,"Fit");});if !self.fit{ui.add(e::Slider::new(&mut self.zoom,0.25..=4.).text("Zoom"));}if ui.button("Undo last mask").clicked(){self.masks.pop();refresh=true;self.allow_none=false;}ui.label(format!("{} applied masks",self.masks.len()));let mut remove=None;e::ScrollArea::vertical().id_salt("masks").max_height(130.).show(ui,|ui|{for(i,r)in self.masks.iter().enumerate(){ui.horizontal(|ui|{ui.label(format!("{}: {},{}–{},{}",i+1,r.x1,r.y1,r.x2,r.y2));if ui.small_button("Remove").clicked(){remove=Some(i)}});}});if let Some(i)=remove{self.masks.remove(i);refresh=true;self.allow_none=false}
ui.separator();ui.horizontal(|ui|{ui.label("OCR language");ui.text_edit_singleline(&mut self.lang);});if ui.button("Find sensitive text (local OCR)").clicked(){if let Some(im)=&self.im{let im=im.clone();let lang=self.lang.clone();let(tx,rx)=mpsc::channel();let c=Arc::new(AtomicBool::new(false));self.job=Some((rx,c.clone()));self.suggestions.clear();self.allow_pending=false;self.msg="Running local OCR…".into();std::thread::spawn(move||{let _=tx.send(suggest(&im,&lang,&||c.load(Ordering::Relaxed)));});}}
let mut action=None;e::ScrollArea::vertical().id_salt("suggest").max_height(150.).show(ui,|ui|{for(i,r)in self.suggestions.iter().enumerate(){ui.horizontal(|ui|{ui.label(&r.label);if ui.small_button("Apply").clicked(){action=Some((i,true))}if ui.small_button("Dismiss").clicked(){action=Some((i,false))}});}});if let Some((i,apply))=action{if !apply||self.masks.len()<10000{let r=self.suggestions.remove(i);if apply{self.masks.push(r);refresh=true;}self.allow_pending=false;}else{self.msg="Mask limit reached".into();}}ui.horizontal(|ui|{if ui.button("Apply all").clicked()&&self.masks.len()+self.suggestions.len()<=10000{self.masks.append(&mut self.suggestions);refresh=true;}if ui.button("Dismiss all").clicked(){self.suggestions.clear();}});ui.separator();if self.masks.is_empty(){ui.checkbox(&mut self.allow_none,"Allow unmasked metadata-only export");}if !self.suggestions.is_empty(){ui.checkbox(&mut self.allow_pending,"Export without pending suggestions");}
if ui.add_enabled(self.im.is_some()&&(self.allow_none||!self.masks.is_empty())&&(self.allow_pending||self.suggestions.is_empty()),e::Button::new("Export protected PNG")).clicked(){if let (Some(im),Some(p))=(&self.im,rfd::FileDialog::new().set_file_name("protected.png").save_file()){self.msg=export(im,&self.masks,&p,self.allow_none).map(|_|"Saved new PNG. Inspect the exported copy before sharing.".into()).unwrap_or_else(|e|e.to_string());}}});
if let Some((_,c))=&self.job{if ui.button("Cancel OCR").clicked(){c.store(true,Ordering::Relaxed)}}ui.label(&self.msg);ui.small("Amber suggestions are NOT redaction. Mask faces, names, QR codes and missed data yourself.");});
            if refresh {
                self.refresh(ctx)
            }
            e::CentralPanel::default().show(ctx, |ui| {
                if let (Some(tex), Some(im)) = (&self.tex, &self.im) {
                    let (w, h) = (im.width() as f32, im.height() as f32);
                    let av = ui.available_size();
                    let scale = if self.fit {
                        (av.x / w).min(av.y / h).min(1.).max(0.001)
                    } else {
                        self.zoom
                    };
                    let size = e::vec2(w * scale, h * scale);
                    let mut new_mask = None;
                    e::ScrollArea::both().show(ui, |ui| {
                        let (response_rect, response) =
                            ui.allocate_exact_size(size, e::Sense::drag());
                        let painter = ui.painter();
                        painter.image(
                            tex.id(),
                            response_rect,
                            e::Rect::from_min_max(e::Pos2::ZERO, e::pos2(1., 1.)),
                            e::Color32::WHITE,
                        );
                        let xy = |x: i64, y: i64| {
                            response_rect.min + e::vec2(x as f32 * scale, y as f32 * scale)
                        };
                        if !self.protected {
                            for r in &self.masks {
                                painter.rect_filled(
                                    e::Rect::from_min_max(xy(r.x1, r.y1), xy(r.x2, r.y2)),
                                    0.,
                                    e::Color32::BLACK,
                                );
                            }
                            for r in &self.suggestions {
                                painter.rect_stroke(
                                    e::Rect::from_min_max(xy(r.x1, r.y1), xy(r.x2, r.y2)),
                                    0.,
                                    e::Stroke::new(2_f32, e::Color32::YELLOW),
                                    e::StrokeKind::Inside,
                                );
                            }
                        }
                        if self.job.is_none() && !self.protected {
                            if response.drag_started() {
                                self.drag = response
                                    .interact_pointer_pos()
                                    .map(|p| p - response_rect.min.to_vec2());
                            }
                            if let (Some(start), Some(end)) =
                                (self.drag, response.interact_pointer_pos())
                            {
                                let end = end - response_rect.min.to_vec2();
                                let r = e::Rect::from_two_pos(
                                    start + response_rect.min.to_vec2(),
                                    end + response_rect.min.to_vec2(),
                                );
                                painter.rect_stroke(
                                    r,
                                    0.,
                                    e::Stroke::new(2_f32, e::Color32::LIGHT_BLUE),
                                    e::StrokeKind::Inside,
                                );
                                if response.drag_stopped() {
                                    new_mask = Rect::manual(
                                        (start.x.min(end.x) / scale).floor() as i64,
                                        (start.y.min(end.y) / scale).floor() as i64,
                                        (start.x.max(end.x) / scale).ceil() as i64,
                                        (start.y.max(end.y) / scale).ceil() as i64,
                                    )
                                    .clipped(w as u32, h as u32);
                                    self.drag = None;
                                }
                            } else if response.drag_stopped() {
                                self.drag = None;
                            }
                        }
                    });
                    if let Some(r) = new_mask {
                        if self.masks.len() < 10000 {
                            self.masks.push(r);
                            self.allow_none = false;
                        }
                    }
                } else {
                    ui.heading("Open a screenshot to begin.");
                }
            });
        }
    }
    eframe::run_native(
        "PrivacyPreview",
        eframe::NativeOptions {
            viewport: e::ViewportBuilder::default().with_inner_size([1100., 850.]),
            ..Default::default()
        },
        Box::new(|cc| {
            cc.egui_ctx.set_visuals(e::Visuals::dark());
            Ok(Box::new(App {
                path: a.image,
                im: None,
                tex: None,
                masks: vec![],
                suggestions: vec![],
                lang: a.ocr_lang,
                job: None,
                protected: false,
                zoom: 1.,
                fit: true,
                drag: None,
                msg: String::new(),
                allow_none: false,
                allow_pending: false,
            }))
        }),
    )
    .map_err(|e| e.to_string().into())
}
