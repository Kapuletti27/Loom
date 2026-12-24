#![forbid(unsafe_code)]
#![allow(dead_code)]
mod base;
mod head;
use image::{ImageFormat, RgbaImage};
use std::{hint::black_box, io::Cursor, time::Instant};
fn fixture(mode: &str, side: u32) -> Vec<u8> {
    let mut seed = 382496u32;
    (0..side * side)
        .flat_map(|n| {
            let (x, y) = (n % side, n / side);
            seed = seed.wrapping_mul(1664525).wrapping_add(1013904223);
            let rgb = [(x / 4) as u8, (y / 4) as u8, ((x + y) / 8) as u8];
            let a = match mode {
                "gradient" => ((x + y) * 255 / (2 * side)) as u8,
                "cutout" => {
                    let dx = x as i64 - side as i64 / 2;
                    let dy = y as i64 - side as i64 / 2;
                    let r = side as i64 / 3;
                    ((r * r - dx * dx - dy * dy) * 16 / r + 127).clamp(0, 255) as u8
                }
                "transparent" => 0,
                "opaque" => 255,
                "sparse" => {
                    if n % 101 == 0 {
                        135
                    } else {
                        255
                    }
                }
                "noise" => return seed.to_le_bytes(),
                _ => unreachable!(),
            };
            [rgb[0], rgb[1], rgb[2], a]
        })
        .collect()
}
#[test]
fn unaligned_and_ragged() {
    for n in 0..1030 {
        for mode in [
            "noise",
            "cutout",
            "opaque",
            "transparent",
            "sparse",
            "gradient",
        ] {
            let mut input = fixture(mode, 20);
            let mut expected = input.clone();
            let start = n % 7;
            base::raw(&mut expected[start..(start + n)]);
            head::raw(&mut input[start..(start + n)]);
            assert_eq!(input, expected);
        }
    }
}
fn main() {
    let reverse = std::env::args().nth(1).as_deref() == Some("reverse");
    let mut cases = vec![
        ("gradient", 1024),
        ("cutout", 1024),
        ("opaque", 1024),
        ("transparent", 513),
        ("noise", 512),
        ("sparse", 512),
        ("cutout", 128),
    ];
    if reverse {
        cases.reverse();
    }
    println!("mode,side,path,pair,batch,base_ns,head_ns");
    for (mode, side) in cases {
        let input = fixture(mode, side);
        let mut reference = input.clone();
        base::raw(&mut reference);
        let mut data = input.clone();
        head::raw(&mut data);
        assert_eq!(data, reference);
        for (name, format) in [
            ("raw", None),
            ("png", Some(ImageFormat::Png)),
            ("webp", Some(ImageFormat::WebP)),
        ] {
            let mut encoded = Cursor::new(Vec::new());
            if let Some(format) = format {
                RgbaImage::from_vec(side, side, input.clone())
                    .unwrap()
                    .write_to(&mut encoded, format)
                    .unwrap();
                assert_eq!(base::open(encoded.get_ref()), reference);
                assert_eq!(head::open(encoded.get_ref()), reference);
            }
            let count = if side < 256 {
                8
            } else if side < 768 {
                2
            } else {
                1
            };
            let mut scratch = vec![input.clone(); count];
            for round in 0..26 {
                let mut duration = [0u128; 2];
                for k in if (round % 2 == 0) ^ reverse {
                    [0, 1]
                } else {
                    [1, 0]
                } {
                    if format.is_none() {
                        for dst in &mut scratch {
                            dst.copy_from_slice(&input);
                        }
                    }
                    let start = Instant::now();
                    if format.is_some() {
                        let decode = [base::open, head::open][k];
                        for _ in 0..count {
                            drop(black_box(decode(black_box(encoded.get_ref()))));
                        }
                    } else {
                        let convert = [base::raw, head::raw][k];
                        for dst in &mut scratch {
                            convert(black_box(dst));
                        }
                    }
                    duration[k] = start.elapsed().as_nanos() / count as u128;
                }
                if round >= 2 {
                    println!(
                        "{mode},{side},{name},{},{count},{},{}",
                        round - 1,
                        duration[0],
                        duration[1]
                    );
                }
            }
        }
    }
}
