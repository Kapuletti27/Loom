use ::gif::{DisposalMethod, Encoder, Frame};
use std::hint::black_box;
use std::io::{self, Write};
use std::time::Instant;

fn fixture(case: &str) -> Vec<u8> {
    let (width, height, count, side) = match case {
        "screen" => (480, 360, 100, 36),
        "large" => (2048, 1536, 10, 96),
        "sticker" => (256, 256, 90, 84),
        "wide" => (512, 300, 80, 16),
        "full" => (480, 270, 80, 0),
        "noise" => (480, 360, 24, 0),
        "tiny" => (16, 16, 200, 0),
        "single" => (480, 270, 1, 0),
        "flat" => (511, 257, 90, 8),
        "limits" => (33, 73, 600, 2),
        "edges" => (205, 157, 150, 4),
        "badge" => (256, 256, 90, 44),
        "quarter" => (512, 256, 80, 64),
        "still" => (320, 180, 110, 12),
        "mixed" => (173, 177, 120, 12),
        "sample" => return include_bytes!("../fixtures/sample.gif").to_vec(),
        _ => panic!("unknown case {case}"),
    };
    let palette: Vec<u8> = (0..=255u8)
        .flat_map(|i| [i, i.wrapping_mul(7), !i])
        .collect();
    let mut data = Vec::new();
    let mut stream = Encoder::new(&mut data, width as u16, height as u16, &palette).unwrap();
    let mut seed = 0xdbc270e9u32;
    for i in 0..count {
        let full = side == 0 || (i == 0 && !matches!(case, "sticker" | "badge"));
        let (w, h) = if full {
            (width, height)
        } else if case == "wide" {
            (width, side)
        } else {
            (side, side)
        };
        let x = (13 * i) % (width - w + 1);
        let y = if full {
            0
        } else if case == "edges" {
            [0, 1, height - h, height / 2][i % 4]
        } else {
            (i * 3 + height / 4) % (height - h + 1)
        };
        let buffer: Vec<u8> = (0..w * h)
            .map(|k| {
                let (col, row) = (k % w, k / w);
                seed = seed.wrapping_mul(1664525).wrapping_add(1013904223);
                match case {
                    "noise" | "limits" => (seed >> 24) as u8,
                    "flat" if i % 3 != 0 => 1,
                    "still" => 2,
                    "sticker" | "badge"
                        if col.abs_diff(w / 2).pow(2) + row.abs_diff(h / 2).pow(2)
                            > (w / 2).pow(2) =>
                    {
                        0
                    }
                    "sticker" | "badge" => 1 + ((i + row / 5 + col / 6) % 12) as u8,
                    "screen" | "large" if full => ((col / 12 ^ row / 14) % 16) as u8,
                    _ => ((col + row + i * 2) % 255 + 1) as u8,
                }
            })
            .collect();
        stream
            .write_frame(&Frame {
                width: w as u16,
                height: h as u16,
                left: x as u16,
                top: y as u16,
                delay: (1 + i % 7) as u16,
                dispose: match case {
                    "sticker" | "badge" => DisposalMethod::Previous,
                    "edges" | "limits" | "mixed" => [
                        DisposalMethod::Keep,
                        DisposalMethod::Previous,
                        DisposalMethod::Background,
                        DisposalMethod::Any,
                    ][i % 4],
                    _ => DisposalMethod::Keep,
                },
                transparent: (matches!(case, "sticker" | "badge" | "noise")).then_some(0),
                buffer: buffer.into(),
                ..Frame::default()
            })
            .unwrap();
    }
    drop(stream);
    data
}

fn main() {
    let mut input = String::new();
    while io::stdin().read_line(&mut input).unwrap() != 0 {
        let mut fields = input.split_whitespace();
        let action = fields.next().unwrap();
        let case = fields.next().unwrap();
        let data = fixture(case);
        let mut output = io::stdout().lock();
        match action {
            "verify" => {
                let media = Media::open(&data).unwrap();
                let mut pixels = vec![0x5a; media.size.bytes];
                let Source::Frames(frames) = &media.source else {
                    unreachable!()
                };
                let len = media.starts.len();
                writeln!(
                    output,
                    "{} {} {} {} {} {}",
                    media.size.width,
                    media.size.height,
                    len,
                    media.duration,
                    data.len(),
                    frames.probe_words()
                )
                .unwrap();
                frames.probe_stream(&mut output);
                for i in (0..len).rev() {
                    frames.render(i, &mut pixels);
                    output.write_all(&media.starts[i].to_le_bytes()).unwrap();
                    output.write_all(&pixels).unwrap();
                }
            }
            "time" => {
                let n: u32 = fields.next().unwrap().parse().unwrap();
                drop(black_box(Media::open(&data).unwrap()));
                let now = Instant::now();
                for _ in 0..n {
                    drop(black_box(Media::open(black_box(&data)).unwrap()));
                }
                writeln!(output, "{}", now.elapsed().as_nanos() / u128::from(n)).unwrap();
            }
            _ => panic!(),
        }
        output.flush().unwrap();
        input.clear();
    }
}
