fn main() {
    let code = grail_cli::run(std::env::args().skip(1).collect());
    std::process::exit(code);
}
