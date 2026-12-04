//! One test per decision, named after the fork it holds.

use todo_list::*;

fn task(title: &str, priority: u32) -> Task {
    Task {
        title: title.into(),
        priority,
        minutes: 15,
    }
}

#[test]
fn page_holds_ten() {
    let list: Vec<Task> = (0..30).map(|i| task(&format!("t{i}"), 1)).collect();
    assert_eq!(page(&list).len(), 10);
}

#[test]
fn half_hour_rounds_up() {
    assert_eq!(estimate_hours(30), 1);
}

#[test]
fn a_duplicate_keeps_higher_priority() {
    let mut list = vec![];
    upsert(&mut list, task("pay rent", 1));
    upsert(&mut list, task("pay rent", 5));
    assert_eq!(list, vec![task("pay rent", 5)]);
}

#[test]
fn empty_title_is_an_error() {
    assert!(parse("|1|10").is_err());
}
