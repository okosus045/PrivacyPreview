use image::{Rgb, RgbImage, Rgba, RgbaImage};
use privacypreview::*;
fn base() -> RgbImage {
    RgbImage::from_pixel(100, 80, Rgb([255; 3]))
}
#[test]
fn clip() {
    let r = Rect::manual(70, 80, -4, 9).clipped(60, 50).unwrap();
    assert_eq!([r.x1, r.y1, r.x2, r.y2], [0, 9, 60, 50]);
    assert!(Rect::manual(0, 0, 0, 5).clipped(10, 10).is_none())
}
#[test]
fn exact() {
    let im = base();
    let out = redact(&im, &[Rect::manual(10, 20, 30, 40)]).unwrap();
    assert_eq!(*out.get_pixel(10, 20), Rgb([0; 3]));
    assert_eq!(*out.get_pixel(29, 39), Rgb([0; 3]));
    assert_eq!(*out.get_pixel(30, 40), Rgb([255; 3]));
    assert_eq!(*im.get_pixel(10, 20), Rgb([255; 3]))
}
#[test]
fn transparency() {
    let d = tempfile::tempdir().unwrap();
    let p = d.path().join("a.png");
    RgbaImage::from_pixel(10, 10, Rgba([255, 0, 255, 0]))
        .save(&p)
        .unwrap();
    assert_eq!(*load(&p).unwrap().get_pixel(0, 0), Rgb([255; 3]));
}
#[test]
fn export_opaque() {
    let d = tempfile::tempdir().unwrap();
    let p = d.path().join("out.png");
    export(&base(), &[Rect::manual(0, 0, 40, 40)], &p, false).unwrap();
    let bytes = std::fs::read(&p).unwrap();
    assert!(!bytes
        .windows(4)
        .any(|s| s == b"eXIf" || s == b"tEXt" || s == b"iCCP"));
    assert_eq!(
        *image::open(&p).unwrap().to_rgb8().get_pixel(10, 10),
        Rgb([0; 3])
    );
    assert!(export(&base(), &[Rect::manual(0, 0, 1, 1)], &p, false).is_err());
    assert_eq!(bytes, std::fs::read(p).unwrap());
}
#[test]
fn allow_unmasked() {
    let d = tempfile::tempdir().unwrap();
    let p = d.path().join("out.png");
    assert!(export(&base(), &[], &p, false).is_err());
    assert!(!p.exists());
    assert!(export(&base(), &[Rect::manual(-5, -5, -1, -1)], &p, false).is_err());
    export(&base(), &[], &p, true).unwrap();
}
#[test]
fn bad_extension() {
    let d = tempfile::tempdir().unwrap();
    assert!(export(&base(), &[], &d.path().join("out.jpg"), true).is_err());
    assert!(parse_rect("1,2,3").is_err())
}
#[test]
fn animated_rejected() {
    let d = tempfile::tempdir().unwrap();
    let p = d.path().join("animated.gif");
    let mut e = image::codecs::gif::GifEncoder::new(std::fs::File::create(&p).unwrap());
    for c in [0, 255] {
        e.encode_frame(image::Frame::new(RgbaImage::from_pixel(
            2,
            2,
            Rgba([c, 0, 0, 255]),
        )))
        .unwrap()
    }
    drop(e);
    assert!(load(&p).is_err())
}
fn tsv(words: &[&str]) -> String {
    let mut s="level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n".to_string();
    for (i, w) in words.iter().enumerate() {
        s.push_str(&format!(
            "5\t1\t1\t1\t1\t{}\t{}\t20\t40\t10\t90\t{w}\n",
            i + 1,
            20 + i * 50
        ));
    }
    s
}
#[test]
fn ocr_spanning() {
    let r = parse_tsv(
        &tsv(&[
            "Email:",
            "fake@example.com",
            "phone:",
            "+1",
            "555",
            "123",
            "4567",
        ]),
        500,
        100,
    )
    .unwrap();
    assert!(r
        .iter()
        .any(|r| r.label.contains("Email") && r.x1 < 70 && r.x2 > 110));
    assert!(r
        .iter()
        .any(|r| r.label.contains("phone") && r.x1 < 170 && r.x2 > 360));
}
#[test]
fn credential_tail() {
    let r = parse_tsv(
        &tsv(&["Authorization:", "Bearer", "fictional-test-token", "extra"]),
        400,
        100,
    )
    .unwrap();
    assert!(r
        .iter()
        .any(|r| r.label.contains("Credential") && r.x1 <= 20 && r.x2 >= 210));
    assert!(r.iter().all(|r| !r.label.contains("fictional")))
}
#[test]
fn false_and_malformed() {
    let mut s = tsv(&["2026-01-01", "999.999.999.999"]);
    s.push_str("bad\trow\n");
    assert!(parse_tsv(&s, 400, 100).unwrap().is_empty());
    assert!(ocr::validate_lang("eng+rus").is_ok());
    assert!(ocr::validate_lang("../bad").is_err())
}
#[test]
fn cli() {
    let d = tempfile::tempdir().unwrap();
    let p =
        std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("examples/synthetic-screenshot.png");
    let out = d.path().join("redacted.png");
    let before = std::fs::read(&p).unwrap();
    let r = std::process::Command::new(env!("CARGO_BIN_EXE_privacypreview"))
        .arg(&p)
        .args(["--mask", "0,0,50,50", "--output"])
        .arg(&out)
        .output()
        .unwrap();
    assert!(r.status.success(), "{:?}", r);
    assert_eq!(
        *image::open(out).unwrap().to_rgb8().get_pixel(20, 20),
        Rgb([0; 3])
    );
    assert_eq!(before, std::fs::read(p).unwrap())
}
#[test]
fn real_ocr_if_installed() {
    if ocr::engine("eng").is_err() {
        return;
    }
    let p =
        std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("examples/synthetic-screenshot.png");
    let im = load(&p).unwrap();
    let r = suggest(&im, "eng", &|| false).unwrap();
    assert!(r.iter().any(|r| r.label.contains("Email")));
    assert!(r.iter().all(|r| !r.label.contains('@')))
}
