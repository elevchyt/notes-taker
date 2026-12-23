// JNI glue between Kotlin (Native.kt) and whisper.cpp / llama.cpp.
//
// Text crosses the boundary as UTF-8 byte arrays: JNI's own strings use "modified UTF-8", which
// aborts on the 4-byte sequences a language model may produce.
#include <android/log.h>
#include <jni.h>

#include <algorithm>
#include <atomic>
#include <string>
#include <vector>

#include "ggml-backend.h"
#include "llama.h"
#include "whisper.h"

#define TAG "NotesTakerNative"
#define LOGI(...) __android_log_print(ANDROID_LOG_INFO, TAG, __VA_ARGS__)
#define LOGE(...) __android_log_print(ANDROID_LOG_ERROR, TAG, __VA_ARGS__)

static void log_cb(ggml_log_level level, const char *text, void *) {
    if (level >= GGML_LOG_LEVEL_WARN && level != GGML_LOG_LEVEL_CONT)
        __android_log_write(ANDROID_LOG_WARN, TAG, text);
}

// Set from any thread to make a running llama generation return early.
static std::atomic<bool> g_abort{false};

static std::string to_string(JNIEnv *env, jbyteArray a) {
    const jsize n = env->GetArrayLength(a);
    std::string s(n, '\0');
    env->GetByteArrayRegion(a, 0, n, reinterpret_cast<jbyte *>(&s[0]));
    return s;
}

static jbyteArray to_bytes(JNIEnv *env, const std::string &s) {
    jbyteArray a = env->NewByteArray((jsize) s.size());
    if (a) env->SetByteArrayRegion(a, 0, (jsize) s.size(), reinterpret_cast<const jbyte *>(s.data()));
    return a;
}

static void throw_state(JNIEnv *env, const char *msg) {
    env->ThrowNew(env->FindClass("java/lang/IllegalStateException"), msg);
}

struct Llm {
    llama_model *model = nullptr;
    llama_context *ctx = nullptr;
};

static std::vector<llama_token> tokenize(const Llm *llm, const std::string &text) {
    const llama_vocab *vocab = llama_model_get_vocab(llm->model);
    int n = -llama_tokenize(vocab, text.data(), (int) text.size(), nullptr, 0, false, true);
    std::vector<llama_token> tokens(n > 0 ? n : 0);
    if (n > 0) llama_tokenize(vocab, text.data(), (int) text.size(), tokens.data(), n, false, true);
    return tokens;
}

#define JNI(ret, name) extern "C" JNIEXPORT ret JNICALL Java_dev_elevchyt_notestaker_Native_##name

JNI(void, init)(JNIEnv *env, jobject, jbyteArray lib_dir) {
    llama_log_set(log_cb, nullptr);
    whisper_log_set(log_cb, nullptr);
    ggml_backend_load_all_from_path(to_string(env, lib_dir).c_str());
    llama_backend_init();
    LOGI("%zu backend(s) loaded; %s", ggml_backend_reg_count(), llama_print_system_info());
}

// ---- whisper --------------------------------------------------------------

JNI(jlong, whisperLoad)(JNIEnv *env, jobject, jbyteArray path) {
    whisper_context_params p = whisper_context_default_params();
    p.use_gpu = false;
    return (jlong) whisper_init_from_file_with_params(to_string(env, path).c_str(), p);
}

JNI(void, whisperFree)(JNIEnv *, jobject, jlong handle) {
    whisper_free((whisper_context *) handle);
}

JNI(jbyteArray, whisperTranscribe)(JNIEnv *env, jobject, jlong handle, jfloatArray samples,
                                   jbyteArray language, jint threads, jboolean translate) {
    auto *ctx = (whisper_context *) handle;
    std::vector<float> pcm(env->GetArrayLength(samples));
    env->GetFloatArrayRegion(samples, 0, (jsize) pcm.size(), pcm.data());
    const std::string lang = to_string(env, language);

    whisper_full_params p = whisper_full_default_params(WHISPER_SAMPLING_GREEDY);
    p.n_threads = threads;
    p.language = lang.c_str();
    p.translate = translate;
    p.no_context = true;
    p.no_timestamps = true;
    p.suppress_nst = true;
    p.print_progress = p.print_realtime = p.print_timestamps = p.print_special = false;

    if (whisper_full(ctx, p, pcm.data(), (int) pcm.size()) != 0) {
        throw_state(env, "whisper.cpp could not transcribe this audio");
        return nullptr;
    }
    std::string out;
    for (int i = 0; i < whisper_full_n_segments(ctx); i++) {
        // Whisper invents text for silence; it also says so.
        if (whisper_full_get_segment_no_speech_prob(ctx, i) > 0.8f) continue;
        out += whisper_full_get_segment_text(ctx, i);
    }
    return to_bytes(env, out);
}

// ---- llama ----------------------------------------------------------------

JNI(jlong, llmLoad)(JNIEnv *env, jobject, jbyteArray path, jint n_ctx, jint threads) {
    auto *llm = new Llm();
    llama_model_params mp = llama_model_default_params();
    mp.n_gpu_layers = 0;
    llm->model = llama_model_load_from_file(to_string(env, path).c_str(), mp);
    if (llm->model) {
        llama_context_params cp = llama_context_default_params();
        cp.n_ctx = n_ctx;
        cp.n_batch = 512;
        cp.n_ubatch = 512;
        cp.n_threads = threads;
        cp.n_threads_batch = threads;
        cp.abort_callback = [](void *) { return g_abort.load(); };
        llm->ctx = llama_init_from_model(llm->model, cp);
    }
    if (!llm->ctx) {
        if (llm->model) llama_model_free(llm->model);
        delete llm;
        return 0;
    }
    return (jlong) llm;
}

JNI(void, llmFree)(JNIEnv *, jobject, jlong handle) {
    auto *llm = (Llm *) handle;
    llama_free(llm->ctx);
    llama_model_free(llm->model);
    delete llm;
}

JNI(jint, llmCountTokens)(JNIEnv *env, jobject, jlong handle, jbyteArray text) {
    return (jint) tokenize((Llm *) handle, to_string(env, text)).size();
}

JNI(void, llmAbort)(JNIEnv *, jobject, jboolean abort) { g_abort = abort; }

// Returns null when aborted.
JNI(jbyteArray, llmGenerate)(JNIEnv *env, jobject, jlong handle, jbyteArray prompt, jint max_tokens,
                             jfloat temperature) {
    auto *llm = (Llm *) handle;
    const llama_vocab *vocab = llama_model_get_vocab(llm->model);
    std::vector<llama_token> tokens = tokenize(llm, to_string(env, prompt));
    if (tokens.size() + max_tokens > llama_n_ctx(llm->ctx)) {
        throw_state(env, "The text is too long for the model's context");
        return nullptr;
    }
    llama_memory_clear(llama_get_memory(llm->ctx), true);

    llama_sampler *smpl = llama_sampler_chain_init(llama_sampler_chain_default_params());
    llama_sampler_chain_add(smpl, llama_sampler_init_top_k(40));
    llama_sampler_chain_add(smpl, llama_sampler_init_top_p(0.9f, 1));
    llama_sampler_chain_add(smpl, llama_sampler_init_temp(temperature));
    llama_sampler_chain_add(smpl, llama_sampler_init_dist(LLAMA_DEFAULT_SEED));

    std::string out;
    bool aborted = false, failed = false;
    const int n_batch = 512;
    for (size_t i = 0; i < tokens.size() && !aborted && !failed; i += n_batch) {
        int n = (int) std::min(tokens.size() - i, (size_t) n_batch);
        int rc = llama_decode(llm->ctx, llama_batch_get_one(tokens.data() + i, n));
        aborted = g_abort;
        failed = rc != 0 && !aborted;
    }
    for (int i = 0; i < max_tokens && !aborted && !failed; i++) {
        llama_token t = llama_sampler_sample(smpl, llm->ctx, -1);
        if (llama_vocab_is_eog(vocab, t)) break;
        char buf[256];
        int n = llama_token_to_piece(vocab, t, buf, sizeof buf, 0, false);
        if (n > 0) out.append(buf, n);
        int rc = llama_decode(llm->ctx, llama_batch_get_one(&t, 1));
        aborted = g_abort;
        failed = rc != 0 && !aborted;
    }
    llama_sampler_free(smpl);
    if (failed) {
        throw_state(env, "llama.cpp could not process this text");
        return nullptr;
    }
    return aborted ? nullptr : to_bytes(env, out);
}
