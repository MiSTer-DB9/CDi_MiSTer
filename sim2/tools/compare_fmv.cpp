// Compare simulator FMV captures with a CPU decode and emit a machine-readable summary.
#include <cstddef>
#include <cstdio>
#define PL_MPEG_IMPLEMENTATION
#include "../imgwrite.h"
#include "../pl_mpeg_pc.h"

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <map>
#include <regex>
#include <sstream>
#include <string>
#include <vector>

namespace fs = std::filesystem;
struct Picture {
    fs::path path;
    int type, temporal;
    unsigned width = 0, height = 0;
    std::vector<uint8_t> pixels;
    bool complete = true;
};

static uint64_t pixel_hash(const Picture &picture) {
    uint64_t hash = 14695981039346656037ull;
    for (uint8_t pixel : picture.pixels) hash = (hash ^ pixel) * 1099511628211ull;
    return hash;
}
struct Capture {
    fs::path video;
    std::vector<Picture> fpga, cpu;
};
using Key = std::pair<int, int>;

static bool read_bmp(const fs::path &path, unsigned &width, unsigned &height, std::vector<uint8_t> &pixels) {
    std::ifstream f(path, std::ios::binary);
    std::vector<uint8_t> b((std::istreambuf_iterator<char>(f)), {});
    auto u16 = [&](size_t p) { return unsigned(b[p]) | (unsigned(b[p + 1]) << 8); };
    auto u32 = [&](size_t p) {
        return uint32_t(b[p]) | (uint32_t(b[p + 1]) << 8) | (uint32_t(b[p + 2]) << 16) | (uint32_t(b[p + 3]) << 24);
    };
    if (b.size() < 54 || b[0] != 'B' || b[1] != 'M' || u32(14) < 40 || u16(26) != 1 || u16(28) != 24 || u32(30) != 0)
        return false;
    width = u32(18);
    height = u32(22);
    if (!width || !height || width > 4096 || height > 4096)
        return false;
    size_t stride = (size_t(width) * 3 + 3) & ~size_t(3), offset = u32(10);
    if (offset > b.size() || stride * height > b.size() - offset)
        return false;
    pixels.resize(size_t(width) * height * 3);
    for (unsigned y = 0; y < height; ++y)
        std::copy_n(b.data() + offset + stride * (height - 1 - y), width * 3, pixels.data() + size_t(y) * width * 3);
    return true;
}

static std::string name(int capture, size_t frame) {
    std::ostringstream s;
    s << "fmv_" << std::setfill('0') << std::setw(2) << capture << '_' << std::setw(3) << frame << ".bmp";
    return s.str();
}

int main(int argc, char **argv) {
    if (argc != 4 && argc != 5) {
        std::cerr << "Usage: compare_fmv OUTPUT_DIR STDERR_LOG CPU_OUTPUT_DIR [CHECKPOINT_HISTORY]\n";
        return 2;
    }
    fs::path dir = argv[1], output = argv[3];
    std::ifstream log(argv[2]);
    if (!log) {
        std::cerr << "Cannot open simulator log\n";
        return 2;
    }
    std::map<int, Capture> captures;
    std::map<int, size_t> merged_restart;
    const std::regex stream(R"(Writing to .*[/\\]fmv_m1v_(\d+)\.bin\s*$)");
    const std::regex frame(R"(FMV Writing .*[/\\](fmv_(\d+)_(\d+)\.bmp) at Fifo Level .* ([IPB]) (\d+)\s*$)");
    const std::regex restart(R"(FMV restart continued trace=(\d+) bytes=(\d+))");
    std::string line;
    std::smatch m;
    while (std::getline(log, line)) {
        if (std::regex_search(line, m, restart)) {
            int id = std::stoi(m[1]);
            size_t position = std::stoull(m[2]);
            auto it = merged_restart.find(id);
            if (it == merged_restart.end() || position > it->second) merged_restart[id] = position;
        } else if (std::regex_search(line, m, stream)) {
            int id = std::stoi(m[1]);
            captures[id].video = dir / ("fmv_m1v_" + m[1].str() + ".bin");
        } else if (std::regex_search(line, m, frame)) {
            int id = std::stoi(m[2]);
            captures[id].fpga.push_back({dir / m[1].str(), m[4] == "I" ? 1 : m[4] == "P" ? 2 : 3, std::stoi(m[5])});
        }
    }
    size_t total_matched = 0, total_different = 0, total_errors = 0;
    std::vector<uint8_t> verified_history;
    if (captures.empty()) std::cout << "FMV comparison: no captures recorded\n";
    fs::create_directories(output);
    for (auto &[id, capture] : captures) {
        std::cout << "Capture " << id << ": ";
        std::ifstream input(capture.video, std::ios::binary);
        std::vector<uint8_t> bytes((std::istreambuf_iterator<char>(input)), {});
        if (capture.video.empty() || !input || bytes.empty()) {
            std::cout << "no usable elementary stream; " << capture.fpga.size() << " FPGA frames unmatched\n";
            continue;
        }
        if (merged_restart.count(id) && merged_restart[id] > 0) {
            std::cout << "restart merged into capture; alignment is unsafe\n";
            continue;
        }
        bool sequence = false, first_picture = false, first_intra = false;
        size_t last_picture = 0, last_end = 0;
        for (size_t i = 0; i + 3 < bytes.size(); ++i) {
            if (bytes[i] || bytes[i + 1] || bytes[i + 2] != 1)
                continue;
            if (bytes[i + 3] == 0xb3)
                sequence = true;
            if (bytes[i + 3] == 0xb7)
                last_end = i;
            if (bytes[i + 3] == 0)
                last_picture = i;
            if (bytes[i + 3] == 0 && !first_picture && i + 5 < bytes.size()) {
                first_picture = true;
                first_intra = ((bytes[i + 5] >> 3) & 7) == 1 && sequence;
            }
        }
        bool stitched_restart = false;
        if ((!sequence || !first_intra) && !merged_restart.count(id) &&
            ((id == 0 && argc == 5) || (id != 0 && !verified_history.empty()))) {
            std::vector<uint8_t> prefix;
            if (id == 0) {
                std::ifstream history(argv[4], std::ios::binary);
                prefix.assign(std::istreambuf_iterator<char>(history), {});
                if (!history || prefix.empty()) { std::cout << "checkpoint history unavailable\n"; continue; }
            } else {
                prefix = verified_history;
                stitched_restart = true;
            }
            prefix.insert(prefix.end(), bytes.begin(), bytes.end());
            bytes.swap(prefix);
            sequence = false; first_picture = false; first_intra = false; last_picture = last_end = 0;
            for (size_t i = 0; i + 3 < bytes.size(); ++i) {
                if (bytes[i] || bytes[i+1] || bytes[i+2] != 1) continue;
                if (bytes[i+3] == 0xb3) sequence = true;
                if (bytes[i+3] == 0xb7) last_end = i;
                if (bytes[i+3] == 0) last_picture = i;
                if (bytes[i+3] == 0 && !first_picture && i+5 < bytes.size()) {
                    first_picture = true; first_intra = sequence && ((bytes[i+5] >> 3) & 7) == 1;
                }
            }
            std::cout << (stitched_restart ? "testing verified history across restart; " : "using checkpoint history; ");
        }
        bool ended = last_end > last_picture;
        if (!sequence || !first_intra) {
            std::cout << "missing sequence header or initial I picture; " << capture.fpga.size()
                      << " FPGA frames unmatched\n";
            continue;
        }
        // The last picture may have been cut by the simulator stopping. Do not
        // feed partial picture data to pl_mpeg, which assumes complete pictures.
        auto complete_history = bytes;
        if (!ended && last_picture)
            bytes.resize(last_picture);
        plm_buffer_t *buffer = plm_buffer_create_with_memory(bytes.data(), bytes.size(), FALSE);
        if (!buffer) {
            std::cout << "cannot open stream\n";
            continue;
        }
        plm_video_t *decoder = plm_video_create_with_buffer(buffer, TRUE);
        if (!decoder) {
            plm_buffer_destroy(buffer);
            std::cout << "cannot create decoder\n";
            continue;
        }
        while (plm_frame_t *frame = plm_video_decode(decoder)) {
            if (!frame->width || !frame->height || frame->width > 4096 || frame->height > 4096) {
                std::cout << "invalid decoded dimensions; ";
                break;
            }
            Picture p;
            p.type = frame->picture_type;
            p.temporal = frame->temporal_ref;
            p.width = frame->width;
            p.height = frame->height;
            p.pixels.resize(size_t(p.width) * p.height * 3);
            plm_frame_to_bgr(frame, p.pixels.data(), p.width * 3);
            p.path = output / name(id, capture.cpu.size());
            if (!WriteBmp(p.path.string().c_str(), p.width, p.height, p.pixels.data())) {
                std::cerr << "Cannot write " << p.path << '\n';
                ++total_errors;
            }
            p.pixels.clear();
            p.pixels.shrink_to_fit();
            capture.cpu.push_back(std::move(p));
        }
        plm_video_destroy(decoder);
        // A stopped simulator often cuts the final picture in the middle.
        if (!ended && !capture.cpu.empty())
            capture.cpu.back().complete = false;
        std::map<Key, std::vector<size_t>> cpus, fpgas;
        std::vector<bool> cpu_matched(capture.cpu.size()), fpga_matched(capture.fpga.size());
        for (size_t i = 0; i < capture.cpu.size(); ++i)
            cpus[{capture.cpu[i].type, capture.cpu[i].temporal}].push_back(i);
        for (size_t i = 0; i < capture.fpga.size(); ++i)
            fpgas[{capture.fpga[i].type, capture.fpga[i].temporal}].push_back(i);
        // A whole metadata sequence can disambiguate temporal references that
        // repeat in every GOP, without using the pixels being measured.
        std::vector<std::pair<size_t, size_t>> pairs;
        std::vector<size_t> offsets;
        if (capture.fpga.size() >= 3 && capture.fpga.size() <= capture.cpu.size()) {
            for (size_t offset = 0; offset + capture.fpga.size() <= capture.cpu.size(); ++offset) {
                bool equal = true;
                for (size_t j = 0; j < capture.fpga.size(); ++j) {
                    const auto &a = capture.cpu[offset + j], &b = capture.fpga[j];
                    if (a.type != b.type || a.temporal != b.temporal) {
                        equal = false;
                        break;
                    }
                }
                if (equal)
                    offsets.push_back(offset);
            }
        }
        if (offsets.size() == 1) {
            for (size_t i = 0; i < capture.fpga.size(); ++i)
                pairs.emplace_back(offsets[0] + i, i);
        } else {
            // Pauses, seeks or checkpoint buffering can leave gaps. Match only
            // contiguous metadata runs that occur exactly once in each stream.
            std::vector<bool> used_cpu(capture.cpu.size()), used_fpga(capture.fpga.size());
            auto equal_picture = [](const Picture &a, const Picture &b) {
                return a.type == b.type && a.temporal == b.temporal;
            };
            for (;;) {
                size_t best_length = 0, best_cpu = 0, best_fpga = 0;
                for (size_t i = 0; i < capture.cpu.size(); ++i) {
                    if (used_cpu[i]) continue;
                    for (size_t j = 0; j < capture.fpga.size(); ++j) {
                        if (used_fpga[j] || !equal_picture(capture.cpu[i], capture.fpga[j])) continue;
                        size_t n = 0;
                        while (i+n < capture.cpu.size() && j+n < capture.fpga.size() &&
                               !used_cpu[i+n] && !used_fpga[j+n] &&
                               equal_picture(capture.cpu[i+n], capture.fpga[j+n])) ++n;
                        if (n < 3 || n <= best_length) continue;
                        auto occurrences = [&](const std::vector<Picture> &pictures) {
                            size_t count = 0;
                            for (size_t k = 0; k+n <= pictures.size(); ++k) {
                                size_t q = 0;
                                while (q < n && equal_picture(pictures[k+q], capture.cpu[i+q])) ++q;
                                if (q == n && ++count > 1) break;
                            }
                            return count;
                        };
                        if (occurrences(capture.cpu) == 1 && occurrences(capture.fpga) == 1) {
                            best_length = n; best_cpu = i; best_fpga = j;
                        }
                    }
                }
                if (!best_length) break;
                for (size_t n = 0; n < best_length; ++n) {
                    pairs.emplace_back(best_cpu+n, best_fpga+n);
                    used_cpu[best_cpu+n] = used_fpga[best_fpga+n] = true;
                }
            }
            for (const auto &[key, indices] : cpus) {
                auto it = fpgas.find(key);
                if (key.first >= 1 && key.first <= 3 && indices.size() == 1 && it != fpgas.end() &&
                    it->second.size() == 1 && !used_cpu[indices[0]] && !used_fpga[it->second[0]])
                    pairs.emplace_back(indices[0], it->second[0]);
            }
        }
        // Repeated GOP metadata can make an otherwise complete sequence
        // ambiguous. Use exact image matches only to choose a unique offset;
        // subsequently compare every aligned picture, including the anchors.
        // This leaves damaged or missing pictures visible as failures.
        bool image_anchored = false;
        long image_offset = 0;
        if ((offsets.size() != 1 || stitched_restart) && capture.cpu.size() >= 3 && capture.fpga.size() >= 3) {
            std::vector<uint64_t> cpu_hash(capture.cpu.size()), fpga_hash(capture.fpga.size());
            std::vector<bool> cpu_valid(capture.cpu.size()), fpga_valid(capture.fpga.size());
            auto load_hash = [](Picture &p, uint64_t &hash) {
                unsigned width, height; std::vector<uint8_t> pixels;
                if (!read_bmp(p.path, width, height, pixels)) return false;
                Picture temporary; temporary.pixels = std::move(pixels);
                hash = pixel_hash(temporary) ^ (uint64_t(width) << 32) ^ height;
                return true;
            };
            for (size_t i = 0; i < capture.cpu.size(); ++i)
                cpu_valid[i] = capture.cpu[i].complete && load_hash(capture.cpu[i], cpu_hash[i]);
            for (size_t i = 0; i < capture.fpga.size(); ++i)
                fpga_valid[i] = load_hash(capture.fpga[i], fpga_hash[i]);
            std::map<long, size_t> scores;
            for (size_t i = 0; i < capture.cpu.size(); ++i) for (size_t j = 0; j < capture.fpga.size(); ++j) {
                if (!cpu_valid[i] || !fpga_valid[j] || cpu_hash[i] != fpga_hash[j] ||
                    capture.cpu[i].type != capture.fpga[j].type || capture.cpu[i].temporal != capture.fpga[j].temporal) continue;
                unsigned cw, ch, fw, fh; std::vector<uint8_t> a, b;
                if (read_bmp(capture.cpu[i].path, cw, ch, a) && read_bmp(capture.fpga[j].path, fw, fh, b) &&
                    cw == fw && ch == fh && a == b) ++scores[long(i) - long(j)];
            }
            size_t best = 0, second = 0; long best_offset = 0;
            for (const auto &[offset, score] : scores) {
                if (score > best) { second = best; best = score; best_offset = offset; }
                else if (score > second) second = score;
            }
            if (best >= 3 && best > second) {
                pairs.clear();
                for (size_t j = 0; j < capture.fpga.size(); ++j) {
                    long i = long(j) + best_offset;
                    if (i >= 0 && size_t(i) < capture.cpu.size() &&
                        capture.cpu[i].type == capture.fpga[j].type &&
                        capture.cpu[i].temporal == capture.fpga[j].temporal)
                        pairs.emplace_back(size_t(i), j);
                }
                image_anchored = true;
                image_offset = best_offset;
                std::cout << "unique image-supported offset " << best_offset << " with " << best << " exact anchors; ";
            }
        }
        if (stitched_restart && !image_anchored) {
            std::cout << "restart continuity could not be established; capture skipped\n";
            continue;
        }
        size_t errors_before = total_errors, differences_before = total_different;
        size_t matched = 0;
        std::vector<std::pair<size_t, size_t>> verified_pairs;
        std::cout << capture.cpu.size() << " CPU frames, " << capture.fpga.size() << " FPGA frames"
                  << (ended ? "\n" : "; stream has no sequence end, final CPU frame excluded\n");
        if (offsets.size() == 1)
            std::cout << "  aligned by unique complete metadata sequence at CPU frame " << offsets[0] << '\n';
        for (const auto &[cpu_index, fpga_index] : pairs) {
            Picture &cpu = capture.cpu[cpu_index], &fpga = capture.fpga[fpga_index];
            Key key{cpu.type, cpu.temporal};
            if (key.first < 1 || key.first > 3)
                continue;
            if (!cpu.complete)
                continue;
            if (!read_bmp(cpu.path, cpu.width, cpu.height, cpu.pixels)) {
                std::cout << "  Cannot read " << cpu.path << '\n';
                ++total_errors;
                continue;
            }
            if (!read_bmp(fpga.path, fpga.width, fpga.height, fpga.pixels)) {
                std::cout << "  Cannot read " << fpga.path << '\n';
                ++total_errors;
                continue;
            }
            if (cpu.width != fpga.width || cpu.height != fpga.height) {
                std::cout << "  Dimension mismatch " << cpu.path.filename() << " " << cpu.width << 'x' << cpu.height
                          << " vs " << fpga.path.filename() << " " << fpga.width << 'x' << fpga.height << '\n';
                ++total_errors;
                continue;
            }
            uint64_t sum = 0, changed = 0;
            int maximum = 0;
            for (size_t i = 0; i < cpu.pixels.size(); i += 3) {
                bool different = false;
                for (int c = 0; c < 3; ++c) {
                    int d = std::abs(int(cpu.pixels[i + c]) - int(fpga.pixels[i + c]));
                    sum += d;
                    maximum = std::max(maximum, d);
                    different |= d != 0;
                }
                changed += different;
            }
            ++matched;
            ++total_matched;
            total_different += changed != 0;
            cpu_matched[cpu_index] = true;
            fpga_matched[fpga_index] = true;
            verified_pairs.emplace_back(cpu_index, fpga_index);
            std::cout << "  " << cpu.path.filename() << " vs " << fpga.path.filename() << " type=" << "?IPB"[key.first]
                      << " temporal=" << key.second << " size=" << cpu.width << 'x' << cpu.height
                      << " changed_pixels=" << changed << " max_channel_delta=" << maximum
                      << " mean_channel_delta=" << double(sum) / cpu.pixels.size() << '\n';
            cpu.pixels.clear();
            cpu.pixels.shrink_to_fit();
            fpga.pixels.clear();
            fpga.pixels.shrink_to_fit();
        }
        // A missing picture in either stream between established matches is
        // an error. Prefixes and suffixes can be incomplete at checkpoints or
        // at the start/end of a capture, so they remain unmatched diagnostics.
        if (verified_pairs.size() >= 2) {
            std::sort(verified_pairs.begin(), verified_pairs.end());
            for (size_t i = 1; i < verified_pairs.size(); ++i) {
                if (verified_pairs[i].second <= verified_pairs[i - 1].second) {
                    std::cout << "  ERROR: matched pictures are in inconsistent order\n";
                    ++total_errors;
                    break;
                }
            }
            auto check_interior = [&](const std::vector<bool> &matched_frames,
                                      const std::vector<Picture> &pictures, const char *label) {
                auto first = std::find(matched_frames.begin(), matched_frames.end(), true);
                auto last = std::find(matched_frames.rbegin(), matched_frames.rend(), true).base();
                for (auto it = first + 1; it != last - 1; ++it) {
                    if (!*it) {
                        size_t index = size_t(it - matched_frames.begin());
                        std::cout << "  ERROR: unmatched " << label << " frame between matches: "
                                  << pictures[index].path.filename() << '\n';
                        ++total_errors;
                    }
                }
            };
            check_interior(cpu_matched, capture.cpu, "CPU");
            check_interior(fpga_matched, capture.fpga, "FPGA");
        }
        // If a picture disappears near the end, alignment may have been
        // anchored by the intact prefix alone. Do not mistake overlapping
        // unmatched pictures for a harmless capture suffix.
        if (image_anchored) {
            for (size_t j = 0; j < capture.fpga.size(); ++j) {
                long i = long(j) + image_offset;
                if (i < 0 || size_t(i) >= capture.cpu.size() || !capture.cpu[i].complete) continue;
                if (!fpga_matched[j] || !cpu_matched[i]) {
                    std::cout << "  ERROR: unaccounted picture in image-aligned overlap: CPU "
                              << capture.cpu[i].path.filename() << " FPGA " << capture.fpga[j].path.filename() << '\n';
                    ++total_errors;
                }
            }
        }
        std::cout << "  matched=" << matched << " unmatched_cpu=" << capture.cpu.size() - matched
                  << " unmatched_fpga=" << capture.fpga.size() - matched << '\n';
        for (size_t i = 0; i < capture.cpu.size(); ++i)
            if (!cpu_matched[i]) {
                const auto &p = capture.cpu[i];
                std::cout << "  unmatched CPU " << p.path.filename() << " type=" << p.type << " temporal=" << p.temporal
                          << (p.complete ? " (missing or ambiguous counterpart)" : " (possibly incomplete)") << '\n';
            }
        for (size_t i = 0; i < capture.fpga.size(); ++i)
            if (!fpga_matched[i]) {
                const auto &p = capture.fpga[i];
                std::cout << "  unmatched FPGA " << p.path.filename() << " type=" << p.type
                          << " temporal=" << p.temporal << '\n';
            }
        if (matched >= 3 && total_errors == errors_before && total_different == differences_before)
            verified_history = std::move(complete_history);
        else
            verified_history.clear();
    }
    std::cout << "FMV_SUMMARY matched=" << total_matched << " different=" << total_different
              << " errors=" << total_errors << '\n';
}
