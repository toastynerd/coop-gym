// Two SameBoy cores joined by a simulated link cable, driven from Python.
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include "gb.h"

typedef struct pair pair_t;
typedef struct { GB_gameboy_t *gb; pair_t *pair; int idx; bool bit; unsigned frames; uint32_t px[256 * 224];
                 unsigned long bits_clocked; } unit_t;
struct pair { unit_t u[2]; bool cable; double debt; double ratio; unsigned long collisions; };

static uint32_t rgb(GB_gameboy_t *gb, uint8_t r, uint8_t g, uint8_t b) { return r << 16 | g << 8 | b; }
static void vblank(GB_gameboy_t *gb, GB_vblank_type_t t) { ((unit_t *)GB_get_user_data(gb))->frames++; }
static void nolog(GB_gameboy_t *gb, const char *s, GB_log_attributes_t a) {}

static void bit_start(GB_gameboy_t *gb, bool bit) { ((unit_t *)GB_get_user_data(gb))->bit = bit; }
static bool bit_end(GB_gameboy_t *gb)
{
    unit_t *u = GB_get_user_data(gb);
    u->bits_clocked++;
    if (!u->pair->cable) return true; // an open input reads 1
    GB_gameboy_t *other = u->pair->u[!u->idx].gb;
    if ((GB_safe_read_memory(other, 0xFF02) & 0x81) == 0x81) u->pair->collisions++;
    bool ret = GB_serial_get_data_bit(other);
    GB_serial_set_data_bit(other, u->bit);
    return ret;
}

pair_t *pair_new(const char *rom, const char *boot, int cgb)
{
    pair_t *p = calloc(1, sizeof *p);
    p->ratio = 1; p->cable = true;
    for (int i = 0; i < 2; i++) {
        unit_t *u = &p->u[i];
        u->pair = p; u->idx = i;
        u->gb = GB_init(GB_alloc(), cgb ? GB_MODEL_CGB_E : GB_MODEL_DMG_B);
        GB_set_user_data(u->gb, u);
        GB_set_log_callback(u->gb, nolog);
        GB_set_rgb_encode_callback(u->gb, rgb);
        GB_set_pixels_output(u->gb, u->px);
        GB_set_vblank_callback(u->gb, vblank);
        GB_set_turbo_mode(u->gb, true, true); // don't sleep to match real time
        GB_set_border_mode(u->gb, GB_BORDER_NEVER);
        GB_set_serial_transfer_bit_start_callback(u->gb, bit_start);
        GB_set_serial_transfer_bit_end_callback(u->gb, bit_end);
        if (GB_load_boot_rom(u->gb, boot) || GB_load_rom(u->gb, rom)) return NULL;
    }
    return p;
}
void pair_free(pair_t *p) { for (int i = 0; i < 2; i++) { GB_free(p->u[i].gb); GB_dealloc(p->u[i].gb); } free(p); }
// Unit 1 runs `ratio` times as fast as unit 0.
void pair_ratio(pair_t *p, double r) { p->ratio = r; }
void pair_cable(pair_t *p, int on) { p->cable = on; }
unsigned long pair_collisions(pair_t *p) { return p->collisions; }
unsigned long unit_bits(pair_t *p, int i) { return p->u[i].bits_clocked; }
void unit_reset(pair_t *p, int i) { GB_reset(p->u[i].gb); }
// Advance both units for one frame's worth of time.
void pair_run(pair_t *p, double cycles)
{
    double t = 0;
    while (t < cycles) {
        unsigned c = GB_run(p->u[0].gb);
        t += c; p->debt += c * p->ratio;
        while (p->debt > 0) p->debt -= GB_run(p->u[1].gb);
    }
}
void unit_run(pair_t *p, int i, double cycles) { double t = 0; while (t < cycles) t += GB_run(p->u[i].gb); }
void pair_render(pair_t *p, int on) { for (int i = 0; i < 2; i++) GB_set_rendering_disabled(p->u[i].gb, !on); }
void unit_key(pair_t *p, int i, int key, int down) { GB_set_key_state(p->u[i].gb, key, down); }
int unit_read(pair_t *p, int i, int addr) { return GB_safe_read_memory(p->u[i].gb, addr); }
void unit_write(pair_t *p, int i, int addr, int v)
{
    GB_gameboy_t *gb = p->u[i].gb;
    if (addr >= 0xC000 && addr < 0xD000) { // directly, as normal writes are ignored during OAM DMA
        ((uint8_t *)GB_get_direct_access(gb, GB_DIRECT_ACCESS_RAM, NULL, NULL))[addr - 0xC000] = v;
    }
    else if (addr >= 0xD000 && addr < 0xE000) {
        size_t size; uint16_t bank;
        uint8_t *ram = GB_get_direct_access(gb, GB_DIRECT_ACCESS_RAM, &size, &bank);
        ram[(bank ? bank : 1) * 0x1000 + addr - 0xD000] = v;
    }
    else GB_write_memory(gb, addr, v);
}
uint32_t *unit_pixels(pair_t *p, int i) { return p->u[i].px; }
int unit_load_battery(pair_t *p, int i, const char *path) { return GB_load_battery(p->u[i].gb, path); }
int unit_save_state(pair_t *p, int i, const char *path) { return GB_save_state(p->u[i].gb, path); }
int unit_load_state(pair_t *p, int i, const char *path) { return GB_load_state(p->u[i].gb, path); }
