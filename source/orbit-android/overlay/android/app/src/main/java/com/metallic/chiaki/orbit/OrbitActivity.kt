// SPDX-License-Identifier: AGPL-3.0-only

package com.metallic.chiaki.orbit

import android.app.Activity
import android.content.Intent
import android.graphics.Color
import android.os.Bundle
import android.text.InputFilter
import android.text.InputType
import android.util.Log
import android.view.Gravity
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.view.WindowManager
import android.widget.Button
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.ScrollView
import android.widget.TextClock
import android.widget.TextView
import androidx.core.content.ContextCompat
import androidx.core.content.res.ResourcesCompat
import androidx.core.view.WindowCompat
import com.metallic.chiaki.R
import com.metallic.chiaki.common.MacAddress
import com.metallic.chiaki.common.Preferences
import com.metallic.chiaki.common.RegisteredHost
import com.metallic.chiaki.common.ext.fitSystemBars
import com.metallic.chiaki.common.getDatabase
import com.metallic.chiaki.lib.ConnectInfo
import com.metallic.chiaki.settings.SettingsActivity
import com.metallic.chiaki.stream.StreamActivity

/** Pairs with the Orbit Play helper on the PS5 and plays, at home or away */
class OrbitActivity: Activity()
{
	companion object
	{
		private const val TAG = "Orbit"
		private const val STATE_SCREEN = "screen"
		private const val MAX_WIDTH = 460
	}

	private lateinit var store: OrbitPreferences
	private lateinit var content: LinearLayout
	private lateinit var message: TextView
	private lateinit var progress: ProgressBar
	private lateinit var cancel: Button
	private val actions = mutableListOf<View>()

	/** The action running now (main thread only) */
	private var running: OrbitFlow? = null
	private enum class Screen { HOME, PAIR, FRIEND }
	private var screen = Screen.HOME
	private lateinit var friend: OrbitPreferences
	/** A newer version, once found */
	private var update: Updates.Release? = null
	private var installing = false

	override fun onCreate(savedInstanceState: Bundle?)
	{
		super.onCreate(savedInstanceState)
		store = OrbitPreferences(this)
		friend = OrbitPreferences(this, friend = true)
		screen = savedInstanceState?.getString(STATE_SCREEN)?.let { Screen.valueOf(it) } ?: Screen.HOME
		val padding = dp(24)
		content = LinearLayout(this).apply {
			orientation = LinearLayout.VERTICAL
			setPadding(dp(18), dp(22), dp(18), padding)
		}
		// The landscape runs behind the status and navigation bars
		WindowCompat.setDecorFitsSystemWindows(window, false)
		window.statusBarColor = Color.TRANSPARENT
		window.navigationBarColor = Color.TRANSPARENT
		val scroll = ScrollView(this).apply {
			isFillViewport = true
			// Centered and no wider than a phone, on tablets and in landscape
			val width = minOf(resources.displayMetrics.widthPixels, dp(MAX_WIDTH))
			addView(FrameLayout(context).apply {
				addView(content, FrameLayout.LayoutParams(width, WRAP_CONTENT, Gravity.CENTER_HORIZONTAL))
			}, MATCH_PARENT, WRAP_CONTENT)
		}
		setContentView(FrameLayout(this).apply {
			addView(ImageView(context).apply {
				setImageResource(R.drawable.upvo_landscape)
				scaleType = ImageView.ScaleType.CENTER_CROP
			}, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
			addView(scroll, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
		})
		scroll.fitSystemBars(keyboard = true)
		show()
	}

	override fun onSaveInstanceState(outState: Bundle)
	{
		super.onSaveInstanceState(outState)
		outState.putString(STATE_SCREEN, screen.name)
	}

	override fun onStart()
	{
		super.onStart()
		// The Wi-Fi can have changed while the app was away
		if(running == null)
			if(store.localOnly) OrbitNetwork.useLocal(this) else OrbitNetwork.useAny(this)
	}

	@Deprecated("Deprecated in Java")
	override fun onBackPressed()
	{
		if(running != null)
			running?.cancel()
		else if(screen != Screen.HOME)
			open(Screen.HOME)
		else
			@Suppress("DEPRECATION") super.onBackPressed()
	}

	private fun open(next: Screen)
	{
		screen = next
		show()
	}

	override fun onDestroy()
	{
		running?.cancel()
		super.onDestroy()
	}

	private fun dp(value: Int) = (value * resources.displayMetrics.density).toInt()

	private fun add(view: View, top: Int = 12, into: LinearLayout = content)
	{
		into.addView(view, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = dp(top) })
	}

	/** A frosted panel; what is added to it goes one below the other */
	private fun card(top: Int) = LinearLayout(this).apply {
		orientation = LinearLayout.VERTICAL
		setBackgroundResource(R.drawable.upvo_card)
		setPadding(dp(20), dp(22), dp(20), dp(20))
	}.also { add(it, top) }

	private fun color(id: Int) = ContextCompat.getColor(this, id)
	private val regular by lazy { ResourcesCompat.getFont(this, R.font.outfit_regular) }
	private val semibold by lazy { ResourcesCompat.getFont(this, R.font.outfit_semibold) }

	private fun text(value: String, size: Float = 16f, color: Int = R.color.md_on_surface, bold: Boolean = false) = TextView(this).apply {
		text = value
		textSize = size
		typeface = if(bold) semibold else regular
		setTextColor(color(color))
		setLineSpacing(0f, 1.15f)
	}

	private fun button(label: Int, primary: Boolean = false, action: () -> Unit) = Button(this).apply {
		setText(label)
		setAllCaps(false)
		textSize = if(primary) 19f else 17f
		typeface = if(primary) semibold else regular
		setTextColor(ContextCompat.getColorStateList(context, R.color.upvo_button_text))
		backgroundTintList = null
		stateListAnimator = null
		setBackgroundResource(if(primary) R.drawable.upvo_button else R.drawable.upvo_button_outline)
		minimumHeight = dp(if(primary) 60 else 54)
		setOnClickListener { action() }
		actions += this
	}

	/** A field under its label. The code is as large as the PS5 shows it. */
	private fun field(into: LinearLayout, label: Int, example: Int, type: Int, value: String?, code: Boolean = false): EditText
	{
		val title = text(getString(label), 15f, R.color.md_on_surface_variant)
		val field = EditText(this).apply {
			id = View.generateViewId()
			setHint(example)
			inputType = type
			setText(value)
			textSize = if(code) 32f else 22f
			typeface = semibold
			setTextColor(color(if(code) R.color.md_primary else R.color.md_on_surface))
			setHintTextColor(color(R.color.md_outline))
			backgroundTintList = null
			setBackgroundResource(R.drawable.upvo_field)
			setPadding(dp(18), dp(12), dp(18), dp(12))
			if(code)
			{
				letterSpacing = 0.18f
				filters = arrayOf(InputFilter.LengthFilter(6))
			}
			actions += this
		}
		title.labelFor = field.id
		add(title, 16, into)
		add(field, 6, into)
		return field
	}

	/** A square of the home screen: an icon over its name and state */
	private fun tile(icon: Int, title: Int, detail: Int, on: Boolean, description: Int, action: () -> Unit) = LinearLayout(this).apply {
		orientation = LinearLayout.VERTICAL
		setBackgroundResource(if(on) R.drawable.upvo_tile_on else R.drawable.upvo_tile)
		setPadding(dp(18), dp(18), dp(18), dp(16))
		addView(ImageView(context).apply { setImageResource(icon) }, dp(28), dp(28))
		add(text(getString(title), 18f, bold = true), 18, this)
		add(text(getString(detail), 14f, R.color.md_on_surface_variant), 0, this)
		contentDescription = getString(description)
		isClickable = true
		isFocusable = true
		setOnClickListener { action() }
		actions += this
	}

	private fun clock(format: String, size: Float, color: Int) = TextClock(this).apply {
		format12Hour = format
		format24Hour = format
		textSize = size
		typeface = regular
		setTextColor(color(color))
		gravity = Gravity.CENTER_HORIZONTAL
		includeFontPadding = false
	}

	/** Builds the screen for what is set up */
	private fun show(notice: String? = null)
	{
		content.removeAllViews()
		actions.clear()
		content.addView(ImageView(this).apply {
			setImageResource(R.drawable.upvo_wordmark)
			adjustViewBounds = true
			contentDescription = getString(R.string.orbit_title)
		}, LinearLayout.LayoutParams(dp(168), WRAP_CONTENT).apply { leftMargin = dp(4) })
		val paired = store.identity != null && store.mac >= 0
		if(screen == Screen.HOME)
		{
			val away = store.linkKey != null
			val local = store.localOnly
			add(clock("HH:mm", 68f, R.color.md_on_surface), 28)
			add(clock("EEEE, d 'de' MMMM", 17f, R.color.md_on_surface_variant), 6)
			val console = card(26)
			console.addView(LinearLayout(this).apply {
				setGravity(Gravity.CENTER_VERTICAL)
				addView(ImageView(context).apply { setImageResource(R.drawable.upvo_mark) }, dp(44), dp(40))
				addView(LinearLayout(context).apply {
					orientation = LinearLayout.VERTICAL
					setPadding(dp(16), 0, 0, 0)
					addView(text(getString(R.string.orbit_mine), 22f, bold = true))
					addView(text(if(paired) getString(R.string.orbit_paired, store.host) else getString(R.string.orbit_mine_first), 15f, R.color.md_on_surface_variant))
				})
			})
			add(button(if(paired) R.string.orbit_play else R.string.orbit_mine_connect, true) { if(paired) play() else open(Screen.PAIR) }.apply { requestFocus() }, 18, console)
			val theirs = card(12)
			theirs.addView(LinearLayout(this).apply {
				setGravity(Gravity.CENTER_VERTICAL)
				addView(ImageView(context).apply { setImageResource(R.drawable.ic_upvo_friends) }, dp(44), dp(40))
				addView(LinearLayout(context).apply {
					orientation = LinearLayout.VERTICAL
					setPadding(dp(16), 0, 0, 0)
					addView(text(getString(R.string.friend_title), 22f, bold = true))
					addView(text(getString(R.string.friend_detail), 15f, R.color.md_on_surface_variant))
				})
			})
			add(button(R.string.friend_enter, true) { open(Screen.FRIEND) }, 18, theirs)
			if(paired) add(LinearLayout(this).apply {
				addView(tile(R.drawable.ic_upvo_wifi, R.string.orbit_local, if(local) R.string.orbit_away_on else R.string.orbit_away_off, local,
					if(local) R.string.orbit_local_disable else R.string.orbit_local_enable) { setLocal(!local) },
					LinearLayout.LayoutParams(0, MATCH_PARENT, 1f).apply { rightMargin = dp(6) })
				addView(tile(R.drawable.ic_upvo_globe, R.string.orbit_away,
					if(local) R.string.orbit_away_paused else if(away) R.string.orbit_away_on else R.string.orbit_away_off, away && !local,
					if(away) R.string.orbit_away_disable else R.string.orbit_away_enable) {
						if(local) message.setText(R.string.orbit_away_local) else setAway(!away) },
					LinearLayout.LayoutParams(0, MATCH_PARENT, 1f).apply { leftMargin = dp(6) })
			})
			if(paired) add(LinearLayout(this).apply {
				addView(tile(R.drawable.ic_upvo_sliders, R.string.orbit_picture, R.string.orbit_picture_detail, false, R.string.orbit_settings) {
					startActivity(Intent(context, SettingsActivity::class.java)) },
					LinearLayout.LayoutParams(0, MATCH_PARENT, 1f).apply { rightMargin = dp(6) })
				addView(tile(R.drawable.ic_upvo_link, R.string.orbit_pairing, R.string.orbit_again, false, R.string.orbit_again) { open(Screen.PAIR) },
					LinearLayout.LayoutParams(0, MATCH_PARENT, 1f).apply { leftMargin = dp(6) })
			})
			if(paired && local)
				add(text(getString(R.string.orbit_local_help), 14f, R.color.md_on_surface_variant).apply { gravity = Gravity.CENTER_HORIZONTAL })
			else if(paired && !away)
				add(text(getString(R.string.orbit_away_first), 14f, R.color.md_on_surface_variant).apply { gravity = Gravity.CENTER_HORIZONTAL })
		}
		else if(screen == Screen.FRIEND)
			showFriend()
		else
		{
			val connect = card(32)
			connect.addView(text(getString(R.string.orbit_connect), 29f, bold = true))
			add(text(getString(R.string.orbit_intro), 16f, R.color.md_on_surface_variant), 6, connect)
			val host = field(connect, R.string.orbit_host, R.string.orbit_host_example, InputType.TYPE_CLASS_PHONE, store.host)
			val code = field(connect, R.string.orbit_code, R.string.orbit_code_example, InputType.TYPE_CLASS_NUMBER, null, true)
			add(button(R.string.orbit_pair, true) { pair(host.text.toString().trim(), code.text.toString().trim()) }, 22, connect)
			add(button(R.string.orbit_back) { open(Screen.HOME) })
		}
		progress = ProgressBar(this).apply { visibility = View.GONE }
		add(progress, 24)
		message = text(notice ?: "").apply { gravity = Gravity.CENTER_HORIZONTAL }
		add(message)
		cancel = button(R.string.orbit_cancel) { running?.cancel() }.apply { visibility = View.GONE }
		actions -= cancel
		add(cancel)
		if(screen == Screen.HOME)
		{
			val known = update
			add(button(R.string.update_look) { if(known == null) lookForUpdate() else install(known) }.apply {
				if(known != null) text = getString(R.string.update_install, known.version)
			}, 18)
		}
		add(text(getString(R.string.orbit_credit), 13f, R.color.md_on_surface_variant).apply { gravity = Gravity.CENTER_HORIZONTAL }, 28)
	}

	/** Runs action off the main thread, then done with its result on it */
	/** @param home the action is with the PS5 on this network, whether or not it has internet */
	private fun <T> run(action: (OrbitFlow) -> T, home: Boolean = store.localOnly, using: OrbitPreferences = store, done: (T) -> Unit)
	{
		if(running != null)
			return
		if(home) OrbitNetwork.useLocal(this) else OrbitNetwork.useAny(this)
		val flow = OrbitFlow(using, using::engine, { step -> runOnUiThread { if(running != null) message.setText(stepText(step)) } })
		running = flow
		actions.forEach { it.isEnabled = false }
		progress.visibility = View.VISIBLE
		cancel.visibility = View.VISIBLE
		message.text = ""
		window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
		Thread({
			var error: String? = null
			val result = try
			{
				action(flow)
			}
			catch(e: OrbitException)
			{
				Log.w(TAG, "Failed: ${e.code}")
				error = e.code
				null
			}
			catch(e: RuntimeException)
			{
				Log.e(TAG, "Failed", e)
				error = e.javaClass.simpleName
				null
			}
			runOnUiThread {
				running = null
				if(isDestroyed)
					return@runOnUiThread
				window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
				actions.forEach { it.isEnabled = true }
				progress.visibility = View.GONE
				cancel.visibility = View.GONE
				message.text = error?.let { if(it == "away_blocked" && using === friend) getString(R.string.friend_error_blocked) else errorText(this, it) } ?: ""
				if(error == null)
					@Suppress("UNCHECKED_CAST") done(result as T)
			}
		}, "Orbit").start()
	}

	private fun pair(host: String, code: String) = run({ flow ->
		flow.trust(host, code)
		val registered = flow.pair { address, pin, account -> registerConsole(address, pin, account) }
		getDatabase(this).saveRegisteredHost(RegisteredHost(registered), null)
		store.mac = MacAddress(registered.serverMac).value
	}, home = true) {
		open(Screen.HOME)
	}

	private fun version() = packageManager.getPackageInfo(packageName, 0).versionName ?: ""

	/** Off the main thread, then its result on it; null for a failure, which is shown */
	private fun <T> background(action: () -> T, done: (T) -> Unit) = Thread({
		val result = try { Result.success(action()) } catch(e: OrbitException) { Result.failure(e) } catch(e: java.io.IOException) { Result.failure(e) }
		runOnUiThread {
			if(isDestroyed)
				return@runOnUiThread
			installing = false
			if(result.isSuccess)
				done(result.getOrThrow())
			else
				message.setText(R.string.update_failed)
		}
	}, "Upvo update").start()

	private fun lookForUpdate()
	{
		if(installing || running != null)
			return
		installing = true
		OrbitNetwork.useAny(this)
		message.setText(R.string.update_looking)
		background({ Updates.look(version()) }) { found ->
			update = found
			show(if(found == null) getString(R.string.update_none, version()) else null)
		}
	}

	private fun install(release: Updates.Release)
	{
		if(installing || running != null)
			return
		installing = true
		OrbitNetwork.useAny(this)
		background({
			val file = Updates.download(release, java.io.File(cacheDir, "update")) { percent ->
				runOnUiThread { if(!isDestroyed) message.text = getString(R.string.update_downloading, percent) }
			}
			UpdateInstaller.install(this, file)
		}) { }
	}

	/** Going to a friend's PS5 */
	private fun showFriend()
	{
		val join = card(32)
		join.addView(text(getString(R.string.friend_title), 29f, bold = true))
		add(text(getString(R.string.friend_intro), 16f, R.color.md_on_surface_variant), 6, join)
		val name = field(join, R.string.friend_name, R.string.friend_name_example, InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_CAP_WORDS, store.player)
		name.filters = arrayOf(InputFilter.LengthFilter(OrbitFlow.NAME_LENGTH))
		val target = field(join, R.string.friend_target, R.string.friend_target_example,
			InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_CAP_CHARACTERS or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS, friend.host)
		add(text(getString(R.string.friend_target_help), 14f, R.color.md_on_surface_variant), 8, join)
		add(button(R.string.friend_ask, true) { visit(name.text.toString().trim(), target.text.toString().trim()) }, 20, join)
		if(friend.linkKey != null)
			add(button(R.string.friend_again) { visit(name.text.toString().trim(), null) }, 10, join)
		add(button(R.string.orbit_back) { open(Screen.HOME) })
	}

	private fun visit(name: String, target: String?)
	{
		if(name.isEmpty())
		{
			message.setText(R.string.friend_error_name)
			return
		}
		store.player = name
		val lan = target != null && target.all { it in '0'..'9' || it == '.' }
		run({ flow ->
			if(!lan && store.linkKey != null)
				OrbitFlow(store, store::engine).releasePorts()
			flow.visit(name, target)
		}, home = lan, using = friend) { route ->
			startActivity(Intent(this, PadActivity::class.java).putExtra(PadActivity.EXTRA_AWAY, route.away))
		}
	}

	private fun setLocal(on: Boolean)
	{
		if(running != null)
			return
		store.localOnly = on
		if(on) OrbitNetwork.useLocal(this) else OrbitNetwork.useAny(this)
		show(if(on) getString(R.string.orbit_local_done) else null)
	}

	private fun setAway(on: Boolean) = run({ flow -> if(on) flow.enableAway() else flow.disableAway() }) {
		show(if(on) getString(R.string.orbit_away_done) else null)
	}

	private fun play() = run({ flow ->
		// A friend's PS5 may hold the ports from an earlier visit
		if(store.linkKey != null && friend.linkKey != null)
			OrbitFlow(friend, friend::engine).releasePorts()
		val route = flow.connect()
		val mac = MacAddress(store.mac)
		val registered = getDatabase(this).registeredHostDao().getByMac(mac).blockingGet() ?: throw OrbitException("not_paired")
		val preferences = Preferences(this)
		ConnectInfo(true, route.address, registered.rpRegistKey, registered.rpKey,
			preferences.videoProfile(mac, true, away = route.away),
			enableDualSense = preferences.dualSenseEnabled, orbit = true)
	}) { connectInfo ->
		// In a task of its own, as MainActivity starts it
		startActivity(Intent(this, StreamActivity::class.java)
			.putExtra(StreamActivity.EXTRA_CONNECT_INFO, connectInfo)
			.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
	}

	private fun stepText(step: OrbitStep) = when(step)
	{
		OrbitStep.FINDING -> R.string.orbit_step_finding
		OrbitStep.TRUSTING -> R.string.orbit_step_trusting
		OrbitStep.PREPARING -> R.string.orbit_step_preparing
		OrbitStep.REGISTERING -> R.string.orbit_step_registering
		OrbitStep.LINK_PS5 -> R.string.orbit_step_link_ps5
		OrbitStep.LINK_PHONE -> R.string.orbit_step_link_phone
		OrbitStep.AWAY_SEARCHING -> R.string.orbit_step_away_searching
		OrbitStep.AWAY_CONNECTING -> R.string.orbit_step_away_connecting
		OrbitStep.FRIEND_WAITING -> R.string.friend_waiting
	}
}
