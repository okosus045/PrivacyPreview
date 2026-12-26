pub mod common;
pub mod imageinput;
pub mod ocr;
use image::{ImageEncoder, RgbImage};
use regex::Regex;
use std::{collections::BTreeMap, io::Write, path::Path, sync::OnceLock};
pub type Result<T> = std::result::Result<T, Box<dyn std::error::Error + Send + Sync>>;
pub use common::load;
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Rect {
    pub x1: i64,
    pub y1: i64,
    pub x2: i64,
    pub y2: i64,
    pub label: String,
}
impl Rect {
    pub fn manual(x1: i64, y1: i64, x2: i64, y2: i64) -> Self {
        Self {
            x1,
            y1,
            x2,
            y2,
            label: "Manual mask".into(),
        }
    }
    pub fn clipped(&self, w: u32, h: u32) -> Option<Self> {
        let (l, r) = (
            self.x1.min(self.x2).max(0),
            self.x1.max(self.x2).min(w as i64),
        );
        let (t, b) = (
            self.y1.min(self.y2).max(0),
            self.y1.max(self.y2).min(h as i64),
        );
        if l >= r || t >= b {
            return None;
        }
        Some(Self {
            x1: l,
            y1: t,
            x2: r,
            y2: b,
            label: self.label.clone(),
        })
    }
}
pub fn parse_rect(v: &str) -> Result<Rect> {
    let p = v
        .split(',')
        .map(str::parse::<i64>)
        .collect::<std::result::Result<Vec<_>, _>>()
        .map_err(|_| "Expected x1,y1,x2,y2")?;
    if p.len() != 4 {
        return Err("Expected x1,y1,x2,y2".into());
    }
    Ok(Rect::manual(p[0], p[1], p[2], p[3]))
}
pub fn redact(im: &RgbImage, regions: &[Rect]) -> Result<RgbImage> {
    common::bound(im)?;
    if regions.len() > 10000 {
        return Err("Too many masks".into());
    }
    let (w, h) = im.dimensions();
    let clipped: Vec<_> = regions.iter().filter_map(|r| r.clipped(w, h)).collect();
    let work = clipped
        .iter()
        .map(|r| ((r.x2 - r.x1) * (r.y2 - r.y1)) as u64)
        .sum::<u64>();
    if work > 400_000_000 {
        return Err("Overlapping mask work limit; simplify masks".into());
    }
    let mut out = im.clone();
    for r in clipped {
        for y in r.y1 as u32..r.y2 as u32 {
            let start = (y as usize * w as usize + r.x1 as usize) * 3;
            let end = (y as usize * w as usize + r.x2 as usize) * 3;
            out.as_mut()[start..end].fill(0);
        }
    }
    Ok(out)
}
pub fn export(im: &RgbImage, regions: &[Rect], path: &Path, allow: bool) -> Result<()> {
    if !path
        .extension()
        .and_then(|e| e.to_str())
        .is_some_and(|e| e.eq_ignore_ascii_case("png"))
    {
        return Err("Choose a new PNG".into());
    }
    if !allow
        && !regions
            .iter()
            .any(|r| r.clipped(im.width(), im.height()).is_some())
    {
        return Err("No valid masks; explicitly permit metadata-only export".into());
    }
    let out = redact(im, regions)?;
    let mut data = vec![];
    image::codecs::png::PngEncoder::new(&mut data).write_image(
        out.as_raw(),
        out.width(),
        out.height(),
        image::ExtendedColorType::Rgb8,
    )?;
    let mut f = common::new_file(path)?;
    f.write_all(&data)?;
    f.sync_all()?;
    Ok(())
}
fn patterns() -> &'static Vec<(&'static str, Regex)> {
    static P: OnceLock<Vec<(&str, Regex)>> = OnceLock::new();
    P.get_or_init(||[
("Email address",r"(?i)\b[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}\b"),
("Possible phone",r"\+?\d[\d ()\-.]{5,}\d"),
("IPv4 address",r"(?:\d{1,3}\.){3}\d{1,3}"),
("Credential label",r"(?i)\b(?:password|passwd|passcode|secret|api[ _-]?key|token|(?:proxy[ _-]?)?authorization|пароль|секрет|токен)\s*[:=]\s*\S.*"),
("Account or code",r"(?i)\b(?:account(?:\s+(?:id|no\.?))?|user[ _-]?id|verification\s+code|otp|код|сч[её]т)\s*[:=]\s*[\w-]{4,}"),
("Link with secret",r"(?i)https?://[^\s]+(?:token|secret|password|key|auth|session)=[^\s]+")].into_iter().map(|(n,r)|(n,Regex::new(r).unwrap())).collect())
}
pub fn parse_tsv(tsv: &str, w: u32, h: u32) -> Result<Vec<Rect>> {
    if tsv.len() > 8 * 1024 * 1024 {
        return Err("OCR result exceeds limit".into());
    }
    let mut lines: BTreeMap<[i64; 4], Vec<(String, Rect)>> = BTreeMap::new();
    let mut seen = 0;
    for line in tsv.lines() {
        let row: Vec<_> = line.splitn(12, '\t').collect();
        if row.len() != 12 || row[0] != "5" || row[11].trim().is_empty() {
            continue;
        }
        let parsed: Option<Vec<i64>> = row[1..10].iter().map(|s| s.parse::<i64>().ok()).collect();
        let Some(p) = parsed else { continue };
        if p[7] <= 0 || p[8] <= 0 {
            continue;
        }
        let Some(r) = Rect::manual(
            p[5],
            p[6],
            p[5].saturating_add(p[7]),
            p[6].saturating_add(p[8]),
        )
        .clipped(w, h) else {
            continue;
        };
        seen += 1;
        if seen > 100_000 {
            return Err("OCR word limit".into());
        }
        lines
            .entry([p[0], p[1], p[2], p[3]])
            .or_default()
            .push((row[11].trim().to_owned(), r));
    }
    let mut unique: BTreeMap<[i64; 4], Rect> = BTreeMap::new();
    for words in lines.values() {
        let mut line = String::new();
        let mut spans = vec![];
        for (s, r) in words {
            if !line.is_empty() {
                line.push(' ')
            }
            let start = line.len();
            line.push_str(s);
            spans.push((start, line.len(), r));
        }
        for (name, re) in patterns() {
            for m in re.find_iter(&line) {
                let s = m.as_str();
                if *name == "Possible phone" {
                    let n = s.chars().filter(|c| c.is_ascii_digit()).count();
                    if !(8..=16).contains(&n)
                        || s.parse::<std::net::Ipv4Addr>().is_ok()
                        || s.len() == 10 && s.as_bytes()[4] == b'-' && s.as_bytes()[7] == b'-'
                    {
                        continue;
                    }
                }
                if *name == "IPv4 address" && s.parse::<std::net::Ipv4Addr>().is_err() {
                    continue;
                }
                if *name == "IPv4 address" || *name == "Possible phone" {
                    let prev = line[..m.start()].chars().next_back();
                    let next = line[m.end()..].chars().next();
                    let blocked = |v: Option<char>| {
                        v.is_some_and(|c| {
                            if *name == "IPv4 address" {
                                c.is_ascii_digit() || c == '.'
                            } else {
                                c.is_alphanumeric() || c == '_'
                            }
                        })
                    };
                    if blocked(prev) || blocked(next) {
                        continue;
                    }
                }
                let boxes: Vec<_> = spans
                    .iter()
                    .filter(|(a, b, _)| m.start() < *b && m.end() > *a)
                    .map(|(_, _, r)| *r)
                    .collect();
                if boxes.is_empty() {
                    continue;
                }
                let pad = ((boxes.iter().map(|r| r.y2 - r.y1).sum::<i64>() as f64
                    / boxes.len() as f64)
                    * 0.18)
                    .round()
                    .max(3.) as i64;
                let r = Rect {
                    x1: boxes.iter().map(|r| r.x1).min().unwrap() - pad,
                    y1: boxes.iter().map(|r| r.y1).min().unwrap() - pad,
                    x2: boxes.iter().map(|r| r.x2).max().unwrap() + pad,
                    y2: boxes.iter().map(|r| r.y2).max().unwrap() + pad,
                    label: name.to_string(),
                };
                if let Some(r) = r.clipped(w, h) {
                    let k = [r.x1, r.y1, r.x2, r.y2];
                    if let Some(old) = unique.get_mut(&k) {
                        if !old.label.contains(name) {
                            old.label.push_str(" / ");
                            old.label.push_str(name);
                        }
                    } else {
                        unique.insert(k, r);
                    }
                    if unique.len() > 10000 {
                        return Err("Too many OCR suggestions".into());
                    }
                }
            }
        }
    }
    let mut out: Vec<_> = unique.into_values().collect();
    out.sort_by_key(|r| (r.y1, r.x1, r.y2, r.x2));
    Ok(out)
}
pub fn suggest(im: &RgbImage, lang: &str, cancel: &impl Fn() -> bool) -> Result<Vec<Rect>> {
    let exe = ocr::engine(lang)?;
    let v = ocr::run(im, &exe, lang, true, 45, cancel)?;
    parse_tsv(&v, im.width(), im.height())
}
