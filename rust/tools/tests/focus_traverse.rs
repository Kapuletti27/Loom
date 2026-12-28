#![forbid(unsafe_code)]

#[allow(dead_code)]
mod recording;

use loom_runtime::{
    controls::batch::Input,
    layout::{box_model::Size, tree::Kind},
    page::{Scroll, Surface},
};
use loom_tools::Value;
use recording::screen::{Host, Screen};

const PAGE: &str = r##"VStack(spacing: 0) {
    Button("Before") {}.frame(width: 132, height: 32).id("before")
    ScrollView {
        List(spacing: 0) {
            for i in range(200) key i {
                Button("Pick \(i)") { emit("pick", i) }.frame(width: 132, height: 32).id("r\(i)")
            }
        }
    }.frame(width: 180, height: 64)
    Button("After") {}.frame(width: 132, height: 32).id("after")
}.fillWidth().fillHeight().background("#ffffff")"##;

fn scroll(screen: &Screen) -> u32 {
    let snapshot = screen.page.snapshot().unwrap();
    let tree = &snapshot.layout.layout.tree;
    tree.nodes.iter().position(|n| n.kind == Kind::Scroll).unwrap() as u32
}

fn traverse(screen: &mut Screen, forward: bool) -> Option<String> {
    let next = screen.input(Input::Traverse { forward }).flatten()?;
    screen.id(next)
}

#[test]
fn traverse_virtual_buttons() {
    let bytes = recording::compile(&[PAGE.into()]);
    let mut failures = Vec::new();
    for ax in [true, false] {
        for (forward, bottom) in [(true, false), (false, true), (true, true), (false, false)] {
            let (key, anchor, row) =
                if forward { ("Tab", "before", 0) } else { ("ShiftTab", "after", 199) };
            let target = format!("r{row}");
            let case = format!("{key} bottom={bottom} ax={ax}");
            let surface = Surface {
                viewport: Size { width: 220., height: 144. },
                accessibility: ax,
                ..Surface::default()
            };
            let mut screen = Screen::open(&bytes, surface);
            if bottom {
                for _ in 0..3 {
                    let layout = screen.page.snapshot().unwrap().layout;
                    let tree = &layout.layout.tree;
                    let e = scroll(&screen);
                    let by = Scroll {
                        instance: layout.instance(e).unwrap(),
                        distance: tree.max_offset(e) - tree.offset(e).y,
                    };
                    screen.page.step(&[], &[by], screen.surface, &mut Host).unwrap();
                }
            }
            for frame in 1..=4 {
                screen.wait(frame as f64);
            }
            assert_eq!(traverse(&mut screen, forward).as_deref(), Some(anchor), "{case}");
            for frame in 5..=8 {
                screen.wait(frame as f64);
            }
            let layout = screen.page.snapshot().unwrap().layout;
            let (_, view) = layout.visible_rows(scroll(&screen), 0.).unwrap();
            let initially_visible = forward != bottom;
            assert_eq!(view.contains(&row), initially_visible, "{case} view={view:?}");
            assert_eq!(screen.named(&target).is_some(), initially_visible, "{case}");

            let focused = traverse(&mut screen, forward);
            for frame in 9..=12 {
                screen.wait(frame as f64);
            }
            let snapshot = screen.page.snapshot().unwrap();
            let spoken: Vec<_> = snapshot
                .access
                .iter()
                .filter(|n| n.focused)
                .map(|n| screen.id(n.instance))
                .collect();
            let ax_ok = if ax { spoken == [Some(target.clone())] } else { spoken.is_empty() };
            screen.calls.clear();
            let _ = screen.input(Input::Key("return"));
            let picked = screen.calls == [(String::from("pick"), vec![Value::Int(row as i64)])];
            println!(
                "RESULT {case} view={view:?} expected={target} actual={focused:?} \
                 ax_focus={spoken:?} enter={:?}",
                screen.calls
            );
            if focused.as_ref() != Some(&target) || !ax_ok || !picked {
                failures.push(case);
            }
        }
    }
    assert!(failures.is_empty(), "wrong focus or activation: {failures:?}");
}
