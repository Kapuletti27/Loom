#![forbid(unsafe_code)]
mod base;
mod head;

use std::hint::black_box;
use std::time::Instant;
use windows::Storage::Streams::DataReader;

fn pattern(w: usize, h: usize, salt: u32) -> Vec<u8> {
    let mut seed = salt;
    (0..w * h)
        .flat_map(|_| {
            seed = seed.wrapping_mul(1664525).wrapping_add(1013904223);
            seed.to_le_bytes()
        })
        .collect()
}

fn check(w: usize, h: usize, rgba: &[u8]) {
    let before = base::nv12(rgba, w);
    let after = head::nv12(rgba, w);
    assert_eq!(before.len(), w * h + (w / 2) * (h / 2) * 2);
    assert!(before == after, "layout {w}x{h}");
    for make in [base::sample, head::sample] {
        let sample = make(rgba, w, 321, 123).unwrap();
        assert_eq!(sample.Timestamp().unwrap().Duration, 321);
        assert_eq!(sample.Duration().unwrap().Duration, 123);
        let buf = sample.Buffer().unwrap();
        assert_eq!(buf.Length().unwrap() as usize, before.len());
        let reader = DataReader::FromBuffer(&buf).unwrap();
        let mut bytes = vec![0; before.len()];
        reader.ReadBytes(&mut bytes).unwrap();
        assert!(bytes == before, "WinRT {w}x{h}");
    }
}

#[test]
fn winrt_bytes_and_timing() {
    for (w, h) in [
        (2, 2),
        (96, 64),
        (256, 256),
        (640, 640),
        (1280, 720),
        (1920, 1080),
        (3840, 2160),
    ] {
        check(w, h, &pattern(w, h, 17));
    }
}

#[test]
fn odd_and_even_dimensions_match() {
    for w in 1..=130 {
        for h in 1..=40 {
            let rgba = pattern(w, h, (w * 97 + h) as u32);
            assert!(base::nv12(&rgba, w) == head::nv12(&rgba, w), "{w}x{h}");
        }
    }
}

#[test]
fn all_rgb_luma_and_many_chroma_blocks() {
    for r in 0..=255u8 {
        let rgba: Vec<_> = (0..=255u8)
            .flat_map(|g| (0..=255u8).flat_map(move |b| [r, g, b, r ^ g ^ b]))
            .collect();
        assert!(base::nv12(&rgba, 256) == head::nv12(&rgba, 256), "red {r}");
    }
}

fn main() {
    let rounds: usize = std::env::args().nth(1).unwrap().parse().unwrap();
    for (w, h, n) in [
        (256, 256, 32),
        (640, 640, 6),
        (1280, 720, 3),
        (1920, 1080, 2),
        (3840, 2160, 1),
    ] {
        let rgba = pattern(w, h, 271828);
        check(w, h, &rgba);
        for api in [false, true] {
            for i in 0..rounds + 2 {
                let mut ns = [0u128; 2];
                for k in if i % 2 == 0 { [0, 1] } else { [1, 0] } {
                    let t = Instant::now();
                    if api {
                        let make = [base::sample, head::sample][k];
                        for j in 0..n {
                            drop(black_box(
                                make(black_box(&rgba), w, j * 1000, 1000).unwrap(),
                            ));
                        }
                    } else {
                        let convert = [base::nv12, head::nv12][k];
                        for _ in 0..n {
                            drop(black_box(convert(black_box(&rgba), w)));
                        }
                    }
                    ns[k] = t.elapsed().as_nanos() / n as u128;
                }
                if i >= 2 {
                    println!("{w},{h},{api},{},{},{}", i - 1, ns[0], ns[1]);
                }
            }
        }
    }
}
