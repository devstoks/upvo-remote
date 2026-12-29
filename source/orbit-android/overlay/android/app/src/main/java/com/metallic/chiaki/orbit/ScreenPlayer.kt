// SPDX-License-Identifier: AGPL-3.0-only

package com.metallic.chiaki.orbit

import android.media.AudioFormat
import android.media.AudioManager
import android.media.AudioTrack
import android.media.MediaCodec
import android.media.MediaCodecList
import android.media.MediaFormat
import android.os.Build
import android.util.Log
import android.view.Surface
import java.nio.ByteBuffer
import java.nio.ByteOrder

/** Shows a [RoomScreen] on a surface and plays its sound, with the phone's own decoders */
class ScreenPlayer(private val screen: RoomScreen, private val surface: Surface, private val onLive: (Boolean) -> Unit): RoomScreen.Listener
{
	companion object
	{
		private const val TAG = "Upvo"
		private const val INPUT_WAIT_US = 20000L

		/** Whether this phone shows HEVC with its own hardware: in software it would be too slow */
		val HEVC by lazy {
			try
			{
				MediaCodecList(MediaCodecList.REGULAR_CODECS).codecInfos.any { codec ->
					!codec.isEncoder && codec.supportedTypes.any { it.equals(MediaFormat.MIMETYPE_VIDEO_HEVC, true) } &&
						(if(Build.VERSION.SDK_INT >= 29) codec.isHardwareAccelerated else !codec.name.startsWith("OMX.google.") && !codec.name.startsWith("c2.android."))
				}
			}
			catch(e: RuntimeException) { false }
		}
	}

	private var header: ByteArray? = null
	private var fresh = false
	private var hevc = false
	/** The decoder whose pictures are shown now */
	@Volatile private var shown: MediaCodec? = null
	private var video: MediaCodec? = null
	private var videoOutput: Thread? = null
	private var audio: MediaCodec? = null
	private var track: AudioTrack? = null
	private val info = MediaCodec.BufferInfo()
	private var time = 0L
	@Volatile private var playing = true

	/** Blocks until the screen ends; returns why, or null when [stop] ended it */
	fun play(): String? = try
	{
		screen.run(this)
	}
	catch(e: RuntimeException)
	{
		// Decoders throw their own kinds of these
		Log.e(TAG, "The screen can't be decoded", e)
		"decoder"
	}
	finally
	{
		release()
	}

	fun stop()
	{
		playing = false
		screen.stop()
	}

	private fun endVideo()
	{
		shown = null
		videoOutput?.join(1000)
		video?.let {
			try { it.stop() } catch(e: IllegalStateException) { }
			it.release()
		}
		video = null
	}

	private fun release()
	{
		playing = false
		endVideo()
		listOfNotNull(audio).forEach { codec ->
			try { codec.stop() } catch(e: IllegalStateException) { }
			codec.release()
		}
		audio = null
		track?.let {
			try { it.pause(); it.flush() } catch(e: IllegalStateException) { }
			it.release()
		}
		track = null
	}

	override fun live() = onLive(true)
	override fun waiting() = onLive(false)

	override fun header(data: ByteArray)
	{
		header = data
		// Another stream: its first whole picture gets a decoder of its own
		fresh = true
	}

	private fun start(): MediaCodec
	{
		val type = if(hevc) MediaFormat.MIMETYPE_VIDEO_HEVC else MediaFormat.MIMETYPE_VIDEO_AVC
		// The better pictures are up to 1080p; the decoder takes the real size from the stream
		val format = if(hevc) MediaFormat.createVideoFormat(type, 1920, 1080) else MediaFormat.createVideoFormat(type, 1280, 720)
		if(hevc)
			format.setInteger(MediaFormat.KEY_MAX_INPUT_SIZE, 2 shl 20)
		header?.takeIf { RoomScreen.isHevc(it) == hevc }?.let { format.setByteBuffer("csd-0", ByteBuffer.wrap(it)) }
		if(Build.VERSION.SDK_INT >= 30)
			format.setInteger("low-latency", 1)
		val codec = MediaCodec.createDecoderByType(type)
		video = codec
		fresh = false
		codec.configure(format, surface, null, 0)
		codec.start()
		shown = codec
		videoOutput = Thread({ show(codec) }, "Upvo picture").apply { start() }
		return codec
	}

	override fun picture(data: ByteArray, whole: Boolean)
	{
		val kind = if(whole) RoomScreen.isHevc(data) ?: hevc else hevc
		if(whole && (fresh || kind != hevc))
			endVideo()
		hevc = kind
		val codec = video ?: if(whole) start() else return
		time += 16667
		// Every picture counts for the next ones: wait for room rather than leave one out
		while(playing)
		{
			val index = codec.dequeueInputBuffer(INPUT_WAIT_US)
			if(index < 0)
				continue
			val room = codec.getInputBuffer(index) ?: return
			if(data.size > room.capacity())
			{
				codec.queueInputBuffer(index, 0, 0, time, 0)
				return
			}
			room.clear()
			room.put(data)
			codec.queueInputBuffer(index, 0, data.size, time, if(whole) MediaCodec.BUFFER_FLAG_KEY_FRAME else 0)
			return
		}
	}

	/** Shows each picture as soon as it is ready */
	private fun show(codec: MediaCodec)
	{
		val info = MediaCodec.BufferInfo()
		try
		{
			while(playing && shown === codec)
			{
				val index = codec.dequeueOutputBuffer(info, INPUT_WAIT_US)
				if(index >= 0)
					codec.releaseOutputBuffer(index, true)
			}
		}
		catch(e: IllegalStateException)
		{
			if(playing && shown === codec)
			{
				Log.e(TAG, "The picture stopped", e)
				screen.stop()
			}
		}
	}

	override fun soundFormat(rate: Int, channels: Int)
	{
		if(audio != null || rate != 48000 || channels !in 1..2)
			return
		try
		{
			val format = MediaFormat.createAudioFormat(MediaFormat.MIMETYPE_AUDIO_OPUS, rate, channels)
			// The identification header of an Opus stream, and no lead-in
			val head = ByteBuffer.allocate(19).order(ByteOrder.LITTLE_ENDIAN)
				.put("OpusHead".toByteArray(Charsets.US_ASCII)).put(1).put(channels.toByte()).putShort(0).putInt(rate).putShort(0).put(0)
			head.flip()
			format.setByteBuffer("csd-0", head)
			for(name in listOf("csd-1", "csd-2"))
				format.setByteBuffer(name, ByteBuffer.allocate(8).order(ByteOrder.nativeOrder()).putLong(0).apply { flip() })
			val layout = if(channels == 2) AudioFormat.CHANNEL_OUT_STEREO else AudioFormat.CHANNEL_OUT_MONO
			val smallest = AudioTrack.getMinBufferSize(rate, layout, AudioFormat.ENCODING_PCM_16BIT)
			@Suppress("DEPRECATION")
			track = AudioTrack(AudioManager.STREAM_MUSIC, rate, layout, AudioFormat.ENCODING_PCM_16BIT, maxOf(smallest, rate * channels * 2 / 12), AudioTrack.MODE_STREAM)
				.apply { play() }
			audio = MediaCodec.createDecoderByType(MediaFormat.MIMETYPE_AUDIO_OPUS).apply {
				configure(format, null, null, 0)
				start()
			}
		}
		catch(e: Exception)
		{
			// A phone that can't play it still shows the picture
			Log.e(TAG, "No sound", e)
			audio?.release()
			audio = null
		}
	}

	override fun sound(data: ByteArray)
	{
		val codec = audio ?: return
		val index = codec.dequeueInputBuffer(0)
		if(index >= 0)
		{
			codec.getInputBuffer(index)?.apply { clear(); put(data) }
			codec.queueInputBuffer(index, 0, data.size, time, 0)
		}
		while(true)
		{
			val ready = codec.dequeueOutputBuffer(info, 0)
			if(ready == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED)
				continue
			if(ready < 0)
				return
			val out = codec.getOutputBuffer(ready)
			if(out != null && info.size > 0)
			{
				out.position(info.offset)
				out.limit(info.offset + info.size)
				// Never waits: sound that doesn't fit is late sound
				track?.write(out, info.size, AudioTrack.WRITE_NON_BLOCKING)
			}
			codec.releaseOutputBuffer(ready, false)
		}
	}
}
