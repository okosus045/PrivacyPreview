import hashlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from PIL import Image, PngImagePlugin
from privacypreview import Rect, clean_rgb, load_screenshot, redact, export_png, parse_tsv, find_ocr
from examples.generate_demo import generate

ROOT=Path(__file__).resolve().parents[1]

def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()

HEADER='level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n'

def tsv(words):
    return HEADER+'\n'.join(f'5\t1\t1\t1\t{line}\t{i}\t{x}\t{y}\t{w}\t{h}\t95\t{text}'
                           for i,(line,x,y,w,h,text) in enumerate(words,1))+'\n'

class MaskTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.folder=Path(self.tmp.name)
        self.src=self.folder/'screenshot оригинал.png'
        self.image=Image.new('RGBA',(100,80),(17,31,43,255))
        self.image.putpixel((0,0),(255,0,255,0))
        metadata=PngImagePlugin.PngInfo();metadata.add_text('Comment','synthetic hidden metadata')
        self.image.save(self.src,pnginfo=metadata)
    def tearDown(self):self.tmp.cleanup()
    def test_drag_normalizes_clips(self):
        self.assertEqual(Rect.from_drag(5.2,9.3,-4,-1,100,80),Rect(0,0,6,10))
        self.assertIsNone(Rect(120,1,140,10).clipped(100,80))
        self.assertEqual(Rect(90,85,110,70).clipped(100,80),Rect(90,70,100,80))
    def test_exact_half_open_mask(self):
        image=Image.new('RGB',(6,6),'red')
        out=redact(image,[Rect(2,2,4,4)])
        for y in range(6):
            for x in range(6):
                self.assertEqual(out.getpixel((x,y)),(0,0,0) if 2<=x<4 and 2<=y<4 else (255,0,0))
        self.assertEqual(image.getpixel((2,2)),(255,0,0))
    def test_hidden_alpha_removed(self):
        clean=clean_rgb(self.image)
        self.assertEqual(clean.mode,'RGB')
        self.assertEqual(clean.getpixel((0,0)),(255,255,255))
        self.assertEqual(clean.getpixel((1,1)),(17,31,43))
    def test_export_no_metadata_no_mutation(self):
        original=sha(self.src)
        out=self.folder/'protected.png'
        export_png(load_screenshot(self.src),[Rect(5,5,50,35)],out)
        self.assertEqual(sha(self.src),original)
        with Image.open(out) as im:
            self.assertEqual(im.mode,'RGB');self.assertEqual(im.info,{})
            self.assertEqual(im.getpixel((5,5)),(0,0,0));self.assertEqual(im.getpixel((50,35)),(17,31,43))
        self.assertNotIn(b'synthetic hidden metadata',out.read_bytes())
    def test_collision_preserves_existing(self):
        original=sha(self.src)
        with self.assertRaises(FileExistsError):export_png(load_screenshot(self.src),[Rect(0,0,5,5)],self.src)
        self.assertEqual(sha(self.src),original)
    def test_no_masks_requires_explicit(self):
        out=self.folder/'empty.png'
        with self.assertRaises(ValueError):export_png(self.image,[],out)
        self.assertFalse(out.exists())
        export_png(self.image,[],out,allow_unmasked=True)
        self.assertTrue(out.exists())
    def test_invalid_export_extension(self):
        with self.assertRaises(ValueError):export_png(self.image,[Rect(0,0,2,2)],self.folder/'out.jpg')
    def test_animated_image_rejected(self):
        a=Image.new('RGB',(10,10),'red');b=Image.new('RGB',(10,10),'blue');p=self.folder/'animated.gif'
        a.save(p,save_all=True,append_images=[b],duration=200)
        with self.assertRaises(ValueError):load_screenshot(p)
    def test_cli_writes_new_png(self):
        out=self.folder/'cli.png'
        run=subprocess.run([sys.executable,str(ROOT/'privacypreview.py'),str(self.src),'--mask','5,5,50,35','--output',str(out)],capture_output=True,check=True,text=True)
        self.assertIn('New flattened PNG written',run.stdout)
        with Image.open(out) as im:self.assertEqual(im.getpixel((5,5)),(0,0,0))
    def test_ocr_parser_redacts_spanning_words(self):
        raw=tsv([(1,10,5,25,10,'Email:'),(1,40,5,90,10,'demo@example.invalid'),(2,5,30,18,10,'+1'),(2,26,30,30,10,'(202)'),(2,60,30,60,10,'555-0142'),(3,5,55,60,10,'192.0.2.14'),(4,5,80,40,10,'Password:'),(4,50,80,80,10,'SYNTHETIC-DEMO')])
        result=parse_tsv(raw,200,100)
        labels={r.label for r in result}
        self.assertEqual(labels,{'Email address','Possible phone','IPv4 address','Credential label'})
        phone=next(r for r in result if r.label=='Possible phone')
        self.assertEqual((phone.x1,phone.x2),(2,123))
        self.assertNotIn('SYNTHETIC-DEMO',str(result))
    def test_false_patterns_and_malformed_ocr(self):
        self.assertEqual(parse_tsv(tsv([(1,5,1,80,10,'999.999.999.999'),(2,5,30,100,10,'2026-01-02')]),130,90),[])
        self.assertEqual(parse_tsv('junk',130,90),[])
    @unittest.skipUnless(shutil.which('tesseract'),'optional Tesseract missing')
    def test_real_ocr_synthetic(self):
        path=self.folder/'synthetic.png';generate(path)
        try: regions=find_ocr(load_screenshot(path), 'eng')
        except RuntimeError as err:
            self.skipTest(f'Tesseract English model unavailable: {err}')
        self.assertIn('Email address',{r.label for r in regions})
        self.assertIn('IPv4 address',{r.label for r in regions})
        self.assertTrue(all('example.invalid' not in r.label for r in regions))

if __name__=='__main__':unittest.main()
