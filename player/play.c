// Two linked Game Boys, one window each. Click a window to control that player.
#include <SDL.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include "gb.h"

enum { W = 160, H = 144, SCALE = 3, RATE = 48000 };
#define FRAME (70224 * 2) // SameBoy counts in 8 MHz units

typedef struct {
    GB_gameboy_t *gb;
    SDL_Window *win;
    SDL_Renderer *ren;
    SDL_Texture *tex;
    const char *save;
    uint32_t back[256 * 224], front[W * H];
    bool bit, new_frame;
} player_t;

static player_t players[2];
static bool cable = true;
static int focus = 0;
static SDL_AudioDeviceID audio;
static int16_t samples[RATE / 4 * 2];
static int sample_count;

static player_t *self(GB_gameboy_t *gb) { return GB_get_user_data(gb); }
static GB_gameboy_t *other(GB_gameboy_t *gb) { return players[self(gb) == &players[0]].gb; }

static uint32_t rgb(GB_gameboy_t *gb, uint8_t r, uint8_t g, uint8_t b) { return 0xFF000000u | r << 16 | g << 8 | b; }
static void on_log(GB_gameboy_t *gb, const char *s, GB_log_attributes_t a) {}
static void on_vblank(GB_gameboy_t *gb, GB_vblank_type_t type)
{
    player_t *p = self(gb);
    memcpy(p->front, p->back, sizeof p->front);
    p->new_frame = true;
}
static void on_sample(GB_gameboy_t *gb, GB_sample_t *s)
{
    if (self(gb) != &players[focus] || sample_count + 2 > (int)SDL_arraysize(samples)) return;
    samples[sample_count++] = s->left;
    samples[sample_count++] = s->right;
}
static void bit_start(GB_gameboy_t *gb, bool bit) { self(gb)->bit = bit; }
static bool bit_end(GB_gameboy_t *gb)
{
    if (!cable) return true; // an open input reads 1
    bool received = GB_serial_get_data_bit(other(gb));
    GB_serial_set_data_bit(other(gb), self(gb)->bit);
    return received;
}

static void fail(const char *what)
{
    SDL_ShowSimpleMessageBox(SDL_MESSAGEBOX_ERROR, "Could not start", what, NULL);
    fprintf(stderr, "error: %s\n", what);
    exit(1);
}
static void set_titles(void)
{
    for (int i = 0; i < 2; i++) {
        char t[80];
        snprintf(t, sizeof t, "Player %d%s%s", i + 1, i == focus ? " (active)" : "", cable ? "" : " - CABLE UNPLUGGED (Cmd+U to reconnect)");
        SDL_SetWindowTitle(players[i].win, t);
    }
}
static void release_keys(int i)
{
    for (int k = 0; k < GB_KEY_MAX; k++) GB_set_key_state(players[i].gb, k, false);
}
static int button(SDL_Scancode k)
{
    switch (k) {
        case SDL_SCANCODE_RIGHT: return GB_KEY_RIGHT;
        case SDL_SCANCODE_LEFT: return GB_KEY_LEFT;
        case SDL_SCANCODE_UP: return GB_KEY_UP;
        case SDL_SCANCODE_DOWN: return GB_KEY_DOWN;
        case SDL_SCANCODE_X: return GB_KEY_A;
        case SDL_SCANCODE_Z: return GB_KEY_B;
        case SDL_SCANCODE_BACKSPACE: return GB_KEY_SELECT;
        case SDL_SCANCODE_RETURN: return GB_KEY_START;
        default: return -1;
    }
}
static void open_player(int i, const char *rom, const char *boot, const char *save, const char *snapshot)
{
    player_t *p = &players[i];
    bool color = strstr(boot, "cgb") != NULL;
    p->save = save;
    p->win = SDL_CreateWindow("", SDL_WINDOWPOS_CENTERED, SDL_WINDOWPOS_CENTERED, W * SCALE, H * SCALE, SDL_WINDOW_RESIZABLE);
    if (!p->win) fail(SDL_GetError());
    SDL_Rect area = {0, 0, 1280, 800};
    SDL_GetDisplayUsableBounds(0, &area);
    SDL_SetWindowPosition(p->win, area.x + area.w / 2 + (i ? 10 : -10 - W * SCALE), area.y + (area.h - H * SCALE) / 2);
    p->ren = SDL_CreateRenderer(p->win, -1, 0);
    if (!p->ren) fail(SDL_GetError());
    SDL_RenderSetLogicalSize(p->ren, W, H);
    p->tex = SDL_CreateTexture(p->ren, SDL_PIXELFORMAT_ARGB8888, SDL_TEXTUREACCESS_STREAMING, W, H);

    p->gb = GB_init(GB_alloc(), color ? GB_MODEL_CGB_E : GB_MODEL_DMG_B);
    GB_set_user_data(p->gb, p);
    GB_set_log_callback(p->gb, on_log);
    GB_set_rgb_encode_callback(p->gb, rgb);
    GB_set_pixels_output(p->gb, p->back);
    GB_set_border_mode(p->gb, GB_BORDER_NEVER);
    GB_set_vblank_callback(p->gb, on_vblank);
    GB_set_turbo_mode(p->gb, true, true); // this program does the pacing
    GB_set_sample_rate(p->gb, RATE);
    GB_apu_set_sample_callback(p->gb, on_sample);
    GB_set_serial_transfer_bit_start_callback(p->gb, bit_start);
    GB_set_serial_transfer_bit_end_callback(p->gb, bit_end);
    if (GB_load_boot_rom(p->gb, boot)) fail("The boot ROM is missing. Run ./setup.sh.");
    if (GB_load_rom(p->gb, rom)) fail("The game ROM is missing. Run ./build.sh.");
    if (!snapshot) GB_load_battery(p->gb, save); // no file on the first run
    else if (GB_load_state(p->gb, snapshot)) fail("The snapshot can't be loaded.");
}
static void run_frame(void)
{
    static double debt;
    for (double t = 0; t < FRAME;) {
        unsigned c = GB_run(players[0].gb);
        t += c;
        debt += c * 1.00002; // no two real Game Boys run at exactly the same speed
        while (debt > 0) debt -= GB_run(players[1].gb);
    }
}

int main(int argc, char **argv)
{
    if (argc < 5) { fprintf(stderr, "usage: play ROM BOOT_ROM SAVE1 SAVE2 [frames to run, for testing, or -1 [SNAPSHOT1 SNAPSHOT2]]\n"); return 1; }
    long limit = argc > 5 ? atol(argv[5]) : -1;
    SDL_SetHint(SDL_HINT_MOUSE_FOCUS_CLICKTHROUGH, "1");
    if (SDL_Init(SDL_INIT_VIDEO | SDL_INIT_AUDIO)) fail(SDL_GetError());
    SDL_AudioSpec want = {.freq = RATE, .format = AUDIO_S16SYS, .channels = 2, .samples = 1024};
    audio = SDL_OpenAudioDevice(NULL, 0, &want, NULL, 0); // carry on silently without a sound device
    if (audio) SDL_PauseAudioDevice(audio, 0);
    for (int i = 1; i >= 0; i--) open_player(i, argv[1], argv[2], argv[3 + i], argc > 7 ? argv[6 + i] : NULL);
    SDL_RaiseWindow(players[0].win);
    set_titles();
    // Nor are they switched on at the same instant. The link takes random turns to decide which
    // one leads, which can't work if both make identical choices.
    // Snapshots are already linked.
    if (argc <= 7) for (double t = 0; t < 7.3 * FRAME;) t += GB_run(players[0].gb);

    double next = SDL_GetPerformanceCounter(), step = SDL_GetPerformanceFrequency() * (double)FRAME / 8388608;
    bool quit = false;
    for (long frame = 0; !quit && frame != limit; frame++) {
        for (SDL_Event e; SDL_PollEvent(&e);) {
            if (e.type == SDL_QUIT) quit = true;
            else if (e.type == SDL_WINDOWEVENT && e.window.event == SDL_WINDOWEVENT_CLOSE) quit = true;
            else if (e.type == SDL_WINDOWEVENT && e.window.event == SDL_WINDOWEVENT_FOCUS_LOST) { release_keys(0); release_keys(1); }
            else if (e.type == SDL_WINDOWEVENT && e.window.event == SDL_WINDOWEVENT_FOCUS_GAINED) {
                focus = e.window.windowID == SDL_GetWindowID(players[1].win);
                set_titles();
            }
            else if ((e.type == SDL_KEYDOWN || e.type == SDL_KEYUP) && !e.key.repeat) {
                bool down = e.type == SDL_KEYDOWN;
                int i = e.key.windowID == SDL_GetWindowID(players[1].win), b = button(e.key.keysym.scancode);
                if (e.key.keysym.mod & KMOD_GUI) { // not a plain key, as those get hit when typing a name
                    if (down && e.key.keysym.scancode == SDL_SCANCODE_U) { cable = !cable; set_titles(); }
                    continue;
                }
                if (b >= 0) GB_set_key_state(players[i].gb, b, down);
                else if (down && e.key.keysym.scancode == SDL_SCANCODE_TAB) { release_keys(i); SDL_RaiseWindow(players[!i].win); }
            }
        }
        run_frame();
        for (int i = 0; i < 2; i++) {
            player_t *p = &players[i];
            if (!p->new_frame) continue;
            p->new_frame = false;
            SDL_UpdateTexture(p->tex, NULL, p->front, W * 4);
            SDL_RenderClear(p->ren);
            SDL_RenderCopy(p->ren, p->tex, NULL, NULL);
            if (!cable) { // a red border
                SDL_SetRenderDrawColor(p->ren, 220, 0, 0, 255);
                SDL_RenderFillRects(p->ren, (SDL_Rect[]){{0, 0, W, 4}, {0, H - 4, W, 4}, {0, 0, 4, H}, {W - 4, 0, 4, H}}, 4);
                SDL_SetRenderDrawColor(p->ren, 0, 0, 0, 255);
            }
            SDL_RenderPresent(p->ren);
        }
        bool fast = SDL_GetKeyboardState(NULL)[SDL_SCANCODE_SPACE];
        if (audio && !fast && SDL_GetQueuedAudioSize(audio) < RATE * 4 / 8) SDL_QueueAudio(audio, samples, sample_count * 2);
        sample_count = 0;
        if (frame % 300 == 299) for (int i = 0; i < 2; i++) GB_save_battery(players[i].gb, players[i].save);
        next += fast ? step / 4 : step;
        double now = SDL_GetPerformanceCounter(), wait = (next - now) * 1000 / SDL_GetPerformanceFrequency();
        if (wait > 1) SDL_Delay((Uint32)wait);
        else if (wait < -100) next = now; // fell far behind (e.g. the Mac slept): don't race to catch up
    }
    for (int i = 0; i < 2; i++) GB_save_battery(players[i].gb, players[i].save);
    if (limit >= 0) for (int i = 0; i < 2; i++) { // for testing: dump what each window last showed
        char name[1100]; snprintf(name, sizeof name, "%s.bmp", players[i].save);
        SDL_Surface *s = SDL_CreateRGBSurfaceWithFormatFrom(players[i].front, W, H, 32, W * 4, SDL_PIXELFORMAT_ARGB8888);
        SDL_SaveBMP(s, name); SDL_FreeSurface(s);
    }
    SDL_Quit();
    return 0;
}
