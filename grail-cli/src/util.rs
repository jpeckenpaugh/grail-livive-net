use std::path::{Path, PathBuf};

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct TimeParseError(pub String);

impl std::fmt::Display for TimeParseError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result { write!(f, "{}", self.0) }
}
impl std::error::Error for TimeParseError {}

pub fn parse_resolution(value: &str) -> Result<i64, String> {
    let s = value.trim().to_lowercase();
    if s.is_empty() { return Err(format!("resolution must look like 30m, 48h, 7d or 1s; got {:?}", value)); }
    let mut num = String::new();
    let mut unit = None;
    for ch in s.chars() {
        if ch.is_ascii_digit() { num.push(ch); }
        else { unit = Some(ch); /* rest */ 
            // ensure rest is just this unit
            let idx = num.len();
            let rest: String = s[idx..].chars().collect();
            if rest.len() != 1 { return Err(format!("resolution must look like 30m, 48h, 7d or 1s; got {:?}", value)); }
            break;
        }
    }
    if num.is_empty() { return Err(format!("resolution must look like 30m, 48h, 7d or 1s; got {:?}", value)); }
    let n: i64 = num.parse().map_err(|_| format!("resolution must look like 30m, 48h, 7d or 1s; got {:?}", value))?;
    let mult = match unit {
        Some('s') => 1,
        Some('m') => 60,
        Some('h') => 3600,
        Some('d') => 86400,
        _ => return Err(format!("resolution must look like 30m, 48h, 7d or 1s; got {:?}", value)),
    };
    Ok(n * mult)
}

pub fn resolution_label(seconds: i64) -> String {
    if seconds % 86400 == 0 { return format!("{}d", seconds / 86400); }
    if seconds % 3600 == 0 { return format!("{}h", seconds / 3600); }
    if seconds % 60 == 0 { return format!("{}m", seconds / 60); }
    format!("{}s", seconds)
}

/// Parse time: unix integer seconds, or ISO-8601 like 2026-01-01T00:00:00Z, or YYYY-MM-DD.
pub fn parse_time(value: &str) -> Result<i64, String> {
    let s = value.trim();
    if s.is_empty() { return Err("empty time".to_string()); }
    // unix integer
    if s.chars().all(|c| c.is_ascii_digit() || (c == '-' && s.starts_with('-'))) {
        return s.parse::<i64>().map_err(|_| format!("invalid unix time: {:?}", value));
    }
    // YYYY-MM-DD
    if s.len() == 10 && s.as_bytes().get(4) == Some(&b'-') && s.as_bytes().get(7) == Some(&b'-') {
        let y: i32 = s[0..4].parse().map_err(|_| format!("invalid date: {:?}", value))?;
        let m: u32 = s[5..7].parse().map_err(|_| format!("invalid date: {:?}", value))?;
        let d: u32 = s[8..10].parse().map_err(|_| format!("invalid date: {:?}", value))?;
        return ymd_hms_to_epoch(y, m, d, 0, 0, 0).ok_or_else(|| format!("invalid date: {:?}", value));
    }
    // ISO-8601 UTC: YYYY-MM-DDTHH:MM:SSZ or +00:00
    // Accept: 2026-01-01T00:00:00Z
    if s.len() >= 19 && s.as_bytes().get(4) == Some(&b'-') && s.as_bytes().get(10) == Some(&b'T') {
        let y: i32 = s[0..4].parse().map_err(|_| format!("invalid datetime: {:?}", value))?;
        let mo: u32 = s[5..7].parse().map_err(|_| format!("invalid datetime: {:?}", value))?;
        let d: u32 = s[8..10].parse().map_err(|_| format!("invalid datetime: {:?}", value))?;
        let hh: u32 = s[11..13].parse().map_err(|_| format!("invalid datetime: {:?}", value))?;
        let mm: u32 = s[14..16].parse().map_err(|_| format!("invalid datetime: {:?}", value))?;
        let ss: u32 = s[17..19].parse().map_err(|_| format!("invalid datetime: {:?}", value))?;
        // ignore fractional seconds and timezone suffix for Z/+00:00
        let rest = &s[19..];
        if !(rest.is_empty() || rest == "Z" || rest == "+00:00" || rest == "+0000" || rest.starts_with('.')) {
            // allow .000Z
            if !(rest.starts_with('.') || rest.ends_with('Z') || rest.ends_with("+00:00")) {
                return Err(format!("unsupported datetime timezone (use UTC/Z): {:?}", value));
            }
        }
        return ymd_hms_to_epoch(y, mo, d, hh, mm, ss).ok_or_else(|| format!("invalid datetime: {:?}", value));
    }
    Err(format!("invalid time (expected unix seconds, YYYY-MM-DD, or ISO-8601 UTC): {:?}", value))
}

pub fn epoch_to_iso(ts: i64) -> String {
    let (y, m, d, hh, mm, ss) = epoch_to_ymd_hms(ts);
    format!("{:04}-{:02}-{:02}T{:02}:{:02}:{:02}Z", y, m, d, hh, mm, ss)
}

pub fn epoch_to_date(ts: i64) -> String {
    let (y, m, d, _, _, _) = epoch_to_ymd_hms(ts);
    format!("{:04}-{:02}-{:02}", y, m, d)
}

fn is_leap(y: i32) -> bool { (y % 4 == 0 && y % 100 != 0) || (y % 400 == 0) }
fn days_in_month(y: i32, m: u32) -> u32 {
    match m {
        1|3|5|7|8|10|12 => 31,
        4|6|9|11 => 30,
        2 => if is_leap(y) { 29 } else { 28 },
        _ => 0,
    }
}

fn days_from_civil(y: i32, m: u32, d: u32) -> Option<i64> {
    if !(1..=12).contains(&m) { return None; }
    let dim = days_in_month(y, m);
    if !(1..=dim).contains(&d) { return None; }
    // algorithm from Howard Hinnant (public domain)
    let y = y as i64 - if m <= 2 { 1 } else { 0 };
    let era = if y >= 0 { y } else { y - 399 } / 400;
    let yoe = (y - era * 400) as u32; // [0, 399]
    let mp = if m > 2 { m as i64 - 3 } else { m as i64 + 9 };
    let doy = (153 * mp + 2) / 5 + d as i64 - 1; // [0, 365]
    let doe = yoe as i64 * 365 + yoe as i64 / 4 - yoe as i64 / 100 + doy;
    Some(era * 146097 + doe - 719468)
}

fn ymd_hms_to_epoch(y: i32, m: u32, d: u32, hh: u32, mm: u32, ss: u32) -> Option<i64> {
    if hh > 23 || mm > 59 || ss > 60 { return None; }
    let days = days_from_civil(y, m, d)?;
    Some(days * 86400 + (hh as i64) * 3600 + (mm as i64) * 60 + ss as i64)
}

fn epoch_to_ymd_hms(ts: i64) -> (i32, u32, u32, u32, u32, u32) {
    let mut days = ts.div_euclid(86400);
    let sod = ts.rem_euclid(86400);
    let hh = (sod / 3600) as u32;
    let mm = ((sod % 3600) / 60) as u32;
    let ss = (sod % 60) as u32;
    // civil from days (Howard Hinnant)
    days += 719468;
    let era = if days >= 0 { days } else { days - 146096 } / 146097;
    let doe = (days - era * 146097) as u32; // [0, 146096]
    let yoe = (doe - doe/1460 + doe/36524 - doe/146096) / 365; // [0, 399]
    let y = yoe as i64 + era * 400;
    let doy = doe - (365*yoe + yoe/4 - yoe/100); // [0, 365]
    let mp = (5*doy + 2)/153; // [0, 11]
    let d = doy - (153*mp+2)/5 + 1; // [1, 31]
    let m = if mp < 10 { mp + 3 } else { mp - 9 }; // [1, 12]
    let year = y + if m <= 2 { 1 } else { 0 };
    (year as i32, m, d, hh, mm, ss)
}

pub fn read_file(path: &Path) -> Result<String, String> {
    std::fs::read_to_string(path).map_err(|e| format!("failed to read {}: {}", path.display(), e))
}

pub fn join(dir: &Path, rel: &str) -> PathBuf {
    let mut p = dir.to_path_buf();
    for part in rel.split('/') {
        if part.is_empty() { continue; }
        p.push(part);
    }
    p
}
