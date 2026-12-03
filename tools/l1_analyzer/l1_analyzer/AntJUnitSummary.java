/*
 * A build listener this harness hands to Apache Ant from outside the project, so that an
 * Ant build prints how many tests ran.
 *
 * WHY THIS EXISTS. Ant's <junit> task writes a machine-readable report only when the build
 * file asks for one. projectlombok/lombok configures its formatter with usefile="false", so
 * every result goes to the console and no XML is written, and we may not edit their
 * build.xml. Ant takes a listener on its own command line (-listener, with -lib naming the
 * directory this class is compiled into), and a listener sees every task just before it
 * runs. So this turns on `printsummary`, which is an attribute of their task that their
 * build file leaves at its default.
 *
 * WHAT IT CHANGES ABOUT THEIR RUN. One thing: Ant adds its own SummaryJUnitResultFormatter,
 * which prints a line per test class reading
 *
 *     Tests run: 12, Failures: 0, Errors: 0, Skipped: 0, Time elapsed: 1.4 sec
 *
 * That is the same line Maven's Surefire prints, which is the line this harness already
 * reads for every Maven repository in the panel. Nothing is added to the classpath, no
 * formatter of theirs is removed, no test is selected or skipped, and the task's
 * haltonfailure setting is left exactly as the project wrote it.
 *
 * WHAT IT DOES NOT REACH. Ant's other test task, <junitlauncher>, which runs JUnit 5, takes
 * its listeners as nested elements and has no summary attribute. A repository using that
 * task gets no count from here, and ant_trace says so rather than reporting zero.
 */
package org.openhonest.slopaudit;

import org.apache.tools.ant.BuildEvent;
import org.apache.tools.ant.BuildException;
import org.apache.tools.ant.BuildListener;
import org.apache.tools.ant.UnknownElement;
import org.apache.tools.ant.taskdefs.optional.junit.JUnitTask;

public class AntJUnitSummary implements BuildListener {

    /*
     * A listener never meets the task a build file wrote. Ant fires this event once per
     * task, and the thing it hands over is an UnknownElement: the placeholder Ant creates
     * while reading the file, which turns into the real task later. Checking the event for
     * a JUnitTask therefore matches nothing, which is what the first version of this class
     * did, and the run it was tested against printed no count and said nothing was wrong.
     * Measured on projectlombok/lombok on 2026-11-13: every one of the 90-odd events named
     * org.apache.tools.ant.UnknownElement and not one named a task type.
     *
     * maybeConfigure() is the call that builds the real task out of the placeholder. It is
     * public, it is what Ant itself calls a moment later, and it returns at once when the
     * real task already exists, so asking for it here brings that moment forward and
     * repeats nothing.
     *
     * A build file that cannot be configured is Ant's own failure to report. Swallowing the
     * exception here and returning leaves the build to raise it where its own reader will
     * see it, which is one line further on; throwing from a listener would replace Ant's
     * message with ours.
     */
    public void taskStarted(BuildEvent event) {
        Object task = event.getTask();
        if (task instanceof UnknownElement) {
            UnknownElement placeholder = (UnknownElement) task;
            try {
                placeholder.maybeConfigure();
            // honest-code-allow: L1.21.8 - a listener has no result to report, so returning reports nothing: Ant raises this same exception one line further on, where its own reader sees Ant's message rather than ours
            } catch (BuildException leaveItToAnt) {
                return;
            }
            task = placeholder.getRealThing();
        }
        if (task instanceof JUnitTask) {
            JUnitTask.SummaryAttribute summary = new JUnitTask.SummaryAttribute();
            summary.setValue("yes");
            ((JUnitTask) task).setPrintsummary(summary);
        }
    }

    /*
     * The other six events, which this listener has nothing to do with. Ant's BuildListener
     * is an interface and not an adapter class, so every one of them has to be declared.
     * They are empty because there is nothing to write in them, not because something is
     * owed: Ant calls each one and discards the return, and a listener that threw from here
     * would end a build over a message it was merely shown.
     *
     * honest-code-allow: L1.21.1 - BuildListener is an interface and not an adapter class, so Java requires all seven methods to be declared; six of them have no body to share and no words to put in a table row
     */
    public void buildStarted(BuildEvent event) { }

    public void buildFinished(BuildEvent event) { }

    public void targetStarted(BuildEvent event) { }

    public void targetFinished(BuildEvent event) { }

    public void taskFinished(BuildEvent event) { }

    public void messageLogged(BuildEvent event) { }
}
