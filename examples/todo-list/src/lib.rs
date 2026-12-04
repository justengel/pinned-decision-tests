//! A tiny textbook todo list: parse tasks, merge duplicates by priority, show one page.

/// Tasks shown on one list page.
pub const PAGE: usize = 10;

#[derive(Debug, Clone, PartialEq)]
pub struct Task {
    pub title: String,
    pub priority: u32,
    pub minutes: u32,
}

/// Parse `title|priority|minutes`.
pub fn parse(line: &str) -> Result<Task, String> {
    let parts: Vec<&str> = line.split('|').collect();
    let [title, priority, minutes] = parts[..] else {
        return Err(format!("expected 3 fields, got {}: {line:?}", parts.len()));
    };
    let title = title.trim().to_string();
    if title.is_empty() {
        return Err("title is required".into());
    }
    let num = |s: &str| s.parse::<u32>().map_err(|_| format!("not a number: {s:?}"));
    Ok(Task {
        title,
        priority: num(priority)?,
        minutes: num(minutes)?,
    })
}

/// Convert a minute estimate to whole hours, rounding half up.
pub fn estimate_hours(minutes: u32) -> u32 {
    (minutes + 30) / 60
}

/// Insert or replace. The same title keeps the higher-priority task.
pub fn upsert(list: &mut Vec<Task>, t: Task) {
    match list.iter_mut().find(|old| old.title == t.title) {
        Some(old) => {
            if t.priority > old.priority {
                *old = t;
            }
        }
        None => list.push(t),
    }
}

pub fn page(list: &[Task]) -> &[Task] {
    &list[..list.len().min(PAGE)]
}
